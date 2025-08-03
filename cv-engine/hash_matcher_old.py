#!/usr/bin/env python3
"""
Hash Matcher - Perceptual hash-based card identification
Compares card images against database of pre-computed hashes
"""

import sqlite3
import numpy as np
import cv2
from PIL import Image
import imagehash
import logging
from typing import List, Dict, Tuple, Optional
import json
from scipy.ndimage import rotate
from skimage.metrics import structural_similarity as ssim
import time

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class HashMatcher:
    """Match cards using perceptual hashes and SSIM"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        self.hash_distance_threshold = 15  # Hamming distance threshold (more lenient)
        self.ssim_threshold = 0.7  # SSIM similarity threshold
        self.hash_size = 32  # Hash size for perceptual hashing
        
        # Cache for frequently accessed hashes
        self.hash_cache = {}
        self.card_cache = {}
        
    def find_hash_matches_streaming(self, query_hashes: Dict[str, str], batch_size: int = 1000) -> List[Dict]:
        """Find hash matches by streaming through database in batches"""
        logger.info("Finding hash matches using streaming approach...")
        
        matches = []
        processed_count = 0
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Get total count for progress tracking
            cursor.execute('''
                SELECT COUNT(*) FROM cards c
                JOIN visual_features vf ON c.id = vf.card_id
                WHERE vf.phash IS NOT NULL AND vf.phash != ''
            ''')
            total_cards = cursor.fetchone()[0]
            logger.info(f"Processing {total_cards} cards with hashes in batches of {batch_size}")
            
            # Process in batches
            offset = 0
            while offset < total_cards:
                query = '''
                    SELECT c.id, c.name, c.set_code, c.collector_number, c.image_uris,
                           vf.phash, vf.dhash, vf.ahash, vf.whash
                    FROM cards c
                    JOIN visual_features vf ON c.id = vf.card_id
                    WHERE vf.phash IS NOT NULL AND vf.phash != ''
                    ORDER BY c.released_at DESC
                    LIMIT ? OFFSET ?
                '''
                
                cursor.execute(query, (batch_size, offset))
                batch_rows = cursor.fetchall()
                
                if not batch_rows:
                    break
                
                # Process this batch
                for row in batch_rows:
                    card_id, name, set_code, collector_number, image_uris, phash, dhash, ahash, whash = row
                    
                    card_hashes = {
                        'phash': phash,
                        'dhash': dhash,
                        'ahash': ahash,
                        'whash': whash
                    }
                    
                    # Calculate distances for each hash type
                    distances = {}
                    valid_hashes = 0
                    
                    for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
                        if query_hashes[hash_type] and card_hashes[hash_type]:
                            try:
                                distance = self.calculate_hash_distance(
                                    query_hashes[hash_type], card_hashes[hash_type]
                                )
                                distances[hash_type] = distance
                                valid_hashes += 1
                            except:
                                distances[hash_type] = float('inf')
                    
                    if valid_hashes == 0:
                        continue
                    
                    # Calculate overall score
                    valid_distances = [d for d in distances.values() if d != float('inf')]
                    if not valid_distances:
                        continue
                        
                    avg_distance = sum(valid_distances) / len(valid_distances)
                    min_distance = min(valid_distances)
                    
                    # Check if any hash type meets threshold
                    if min_distance <= self.hash_distance_threshold:
                        confidence = max(0.0, 1.0 - (avg_distance / 32.0))  # Normalize to 0-1
                        
                        match = {
                            'card_id': card_id,
                            'name': name,
                            'set_code': set_code,
                            'collector_number': collector_number,
                            'image_uris': json.loads(image_uris) if image_uris else {},
                            'confidence': confidence,
                            'avg_distance': avg_distance,
                            'min_distance': min_distance,
                            'distances': distances,
                            'match_method': 'hash_streaming'
                        }
                        
                        matches.append(match)
                
                processed_count += len(batch_rows)
                offset += batch_size
                
                # Log progress every 10 batches
                if (offset // batch_size) % 10 == 0:
                    logger.info(f"Processed {processed_count}/{total_cards} cards, found {len(matches)} potential matches")
                
                # Early termination if we found good matches
                if len(matches) >= 20:  # Stop if we have enough good candidates
                    break
        
        # Sort by confidence (descending)
        matches.sort(key=lambda x: x['confidence'], reverse=True)
        logger.info(f"Found {len(matches)} hash matches using streaming approach")
        
        return matches[:10]  # Return top 10 matches
    
    def calculate_card_hash(self, image: np.ndarray, hash_type: str = 'phash') -> str:
        """Calculate perceptual hash for a card image"""
        try:
            # Convert to PIL Image
            if len(image.shape) == 3:
                pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            else:
                pil_image = Image.fromarray(image)
            
            # Calculate hash based on type
            if hash_type == 'phash':
                hash_obj = imagehash.phash(pil_image, hash_size=self.hash_size)
            elif hash_type == 'dhash':
                hash_obj = imagehash.dhash(pil_image, hash_size=self.hash_size)
            elif hash_type == 'ahash':
                hash_obj = imagehash.average_hash(pil_image, hash_size=self.hash_size)
            elif hash_type == 'whash':
                hash_obj = imagehash.whash(pil_image, hash_size=self.hash_size)
            else:
                raise ValueError(f"Unknown hash type: {hash_type}")
            
            return str(hash_obj)
            
        except Exception as e:
            logger.error(f"Failed to calculate {hash_type} hash: {e}")
            return None
    
    def calculate_hash_distance(self, hash1: str, hash2: str) -> int:
        """Calculate Hamming distance between two hashes"""
        try:
            # Convert hex strings to imagehash objects
            h1 = imagehash.hex_to_hash(hash1)
            h2 = imagehash.hex_to_hash(hash2)
            
            # Calculate Hamming distance
            return h1 - h2
            
        except Exception as e:
            logger.error(f"Failed to calculate hash distance: {e}")
            return float('inf')
    
    def find_hash_matches(self, query_image: np.ndarray, max_matches: int = 50) -> List[Dict]:
        """Find cards with similar perceptual hashes"""
        logger.info("Finding hash matches...")
        start_time = time.time()
        
        # Calculate hashes for query image
        query_hashes = {}
        for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
            query_hashes[hash_type] = self.calculate_card_hash(query_image, hash_type)
        
        if not any(query_hashes.values()):
            logger.warning("Failed to calculate hashes for query image")
            return []
        
        # Use streaming approach to search full database
        matches = self.find_hash_matches_streaming(query_hashes, batch_size=2000)
        
        for card_id, card_data in self.hash_cache.items():
            card_hashes = card_data['hashes']
            
            # Calculate distances for each hash type
            distances = {}
            for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
                if query_hashes[hash_type] and card_hashes[hash_type]:
                    distance = self.calculate_hash_distance(
                        query_hashes[hash_type], card_hashes[hash_type]
                    )
                    distances[hash_type] = distance
                else:
                    distances[hash_type] = float('inf')
            
            # Use primary hash (phash) for filtering
            primary_distance = distances.get('phash', float('inf'))
            
            if primary_distance <= self.hash_distance_threshold:
                # Calculate composite score using multiple hash types
                valid_distances = [d for d in distances.values() if d != float('inf')]
                
                if valid_distances:
                    avg_distance = np.mean(valid_distances)
                    min_distance = min(valid_distances)
                    
                    # Confidence based on distance (lower is better)
                    confidence = max(0, 1 - (avg_distance / self.hash_distance_threshold))
                    
                    match = {
                        'card_id': card_id,
                        'name': card_data['name'],
                        'set_code': card_data['set_code'],
                        'collector_number': card_data['collector_number'],
                        'image_uris': card_data['image_uris'],
                        'distances': distances,
                        'avg_distance': avg_distance,
                        'min_distance': min_distance,
                        'confidence': confidence,
                        'match_type': 'hash'
                    }
                    
                    matches.append(match)
        
        # Sort by average distance (lower is better)
        matches.sort(key=lambda x: x['avg_distance'])
        
        # Limit results
        matches = matches[:max_matches]
        
        elapsed = time.time() - start_time
        logger.info(f"Found {len(matches)} hash matches in {elapsed:.2f}s")
        
        return matches
    
    def calculate_ssim_similarity(self, img1: np.ndarray, img2: np.ndarray) -> float:
        """Calculate SSIM similarity between two images"""
        try:
            # Convert to grayscale if needed
            if len(img1.shape) == 3:
                gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY)
            else:
                gray1 = img1
                
            if len(img2.shape) == 3:
                gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)
            else:
                gray2 = img2
            
            # Resize to same dimensions
            target_size = (300, 420)  # Approximate MTG card ratio
            gray1 = cv2.resize(gray1, target_size)
            gray2 = cv2.resize(gray2, target_size)
            
            # Calculate SSIM
            similarity = ssim(gray1, gray2)
            
            return similarity
            
        except Exception as e:
            logger.error(f"Failed to calculate SSIM: {e}")
            return 0.0
    
    def download_reference_image(self, image_uris: Dict) -> Optional[np.ndarray]:
        """Download reference image for SSIM comparison"""
        import requests
        from io import BytesIO
        
        try:
            # Try different image sizes
            for size in ['normal', 'large', 'small']:
                if size in image_uris:
                    url = image_uris[size]
                    
                    response = requests.get(url, timeout=10)
                    response.raise_for_status()
                    
                    # Convert to OpenCV image
                    image_array = np.frombuffer(response.content, np.uint8)
                    image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
                    
                    if image is not None:
                        return image
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to download reference image: {e}")
            return None
    
    def refine_matches_with_ssim(self, query_image: np.ndarray, 
                                hash_matches: List[Dict], 
                                max_ssim_checks: int = 10) -> List[Dict]:
        """Refine hash matches using SSIM comparison"""
        logger.info(f"Refining top {min(len(hash_matches), max_ssim_checks)} matches with SSIM...")
        
        # Take top hash matches for SSIM refinement
        candidates = hash_matches[:max_ssim_checks]
        
        for candidate in candidates:
            try:
                # Download reference image
                ref_image = self.download_reference_image(candidate['image_uris'])
                
                if ref_image is not None:
                    # Calculate SSIM similarity
                    ssim_score = self.calculate_ssim_similarity(query_image, ref_image)
                    candidate['ssim_score'] = ssim_score
                    
                    # Update confidence based on SSIM
                    hash_confidence = candidate['confidence']
                    ssim_confidence = ssim_score
                    
                    # Weighted combination (favor SSIM for final decision)
                    combined_confidence = (hash_confidence * 0.3 + ssim_confidence * 0.7)
                    candidate['confidence'] = combined_confidence
                    candidate['match_type'] = 'hash+ssim'
                    
                    logger.info(f"SSIM for {candidate['name']}: {ssim_score:.3f} "
                              f"(combined confidence: {combined_confidence:.3f})")
                else:
                    candidate['ssim_score'] = 0.0
                    logger.warning(f"Could not download reference image for {candidate['name']}")
                    
            except Exception as e:
                logger.error(f"SSIM calculation failed for {candidate['name']}: {e}")
                candidate['ssim_score'] = 0.0
        
        # Re-sort by combined confidence
        candidates.sort(key=lambda x: x['confidence'], reverse=True)
        
        return candidates
    
    def match_card_with_rotations(self, query_image: np.ndarray) -> List[Dict]:
        """Try matching with different rotations"""
        logger.info("Trying card matching with rotations...")
        
        all_matches = []
        rotations = [0, 90, 180, 270]
        
        for angle in rotations:
            logger.info(f"Trying rotation: {angle}°")
            
            # Rotate image
            if angle == 0:
                rotated_image = query_image
            else:
                rotated_image = rotate(query_image, angle, reshape=True)
                rotated_image = np.uint8(rotated_image)
            
            # Find matches for this rotation
            matches = self.find_hash_matches(rotated_image, max_matches=20)
            
            # Add rotation info to matches
            for match in matches:
                match['rotation'] = angle
                match['confidence'] *= (1.0 - angle / 360 * 0.1)  # Slight penalty for rotation
            
            all_matches.extend(matches)
        
        # Remove duplicates and sort by confidence
        seen_cards = set()
        unique_matches = []
        
        for match in sorted(all_matches, key=lambda x: x['confidence'], reverse=True):
            card_key = (match['card_id'], match.get('rotation', 0))
            if card_key not in seen_cards:
                seen_cards.add(card_key)
                unique_matches.append(match)
        
        return unique_matches[:50]  # Return top 50 unique matches
    
    def identify_card(self, query_image: np.ndarray, use_ssim: bool = True) -> Dict:
        """Main card identification method"""
        logger.info("Starting card identification...")
        start_time = time.time()
        
        results = {
            'success': False,
            'matches': [],
            'best_match': None,
            'match_type': 'none',
            'confidence': 0.0,
            'processing_time': 0.0
        }
        
        try:
            # Find hash matches (with rotations)
            hash_matches = self.match_card_with_rotations(query_image)
            
            if not hash_matches:
                logger.info("No hash matches found")
                results['processing_time'] = time.time() - start_time
                return results
            
            logger.info(f"Found {len(hash_matches)} potential hash matches")
            
            # Refine with SSIM if requested
            if use_ssim and hash_matches:
                refined_matches = self.refine_matches_with_ssim(query_image, hash_matches, max_ssim_checks=5)
            else:
                refined_matches = hash_matches
            
            # Store results
            results['matches'] = refined_matches[:10]  # Top 10 matches
            
            if refined_matches:
                best_match = refined_matches[0]
                results['best_match'] = best_match
                results['success'] = best_match['confidence'] >= 0.5
                results['confidence'] = best_match['confidence']
                results['match_type'] = best_match['match_type']
                
                logger.info(f"Best match: {best_match['name']} "
                          f"({best_match['set_code']} #{best_match['collector_number']}) "
                          f"- confidence: {best_match['confidence']:.3f}")
            
        except Exception as e:
            logger.error(f"Card identification failed: {e}")
            results['error'] = str(e)
        
        results['processing_time'] = time.time() - start_time
        logger.info(f"Card identification completed in {results['processing_time']:.2f}s")
        
        return results

def main():
    """Test the hash matcher"""
    import sys
    
    if len(sys.argv) != 2:
        print("Usage: python hash_matcher.py <card_image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Identifying card in {image_path}...")
    
    # Match card
    matcher = HashMatcher()
    results = matcher.identify_card(image, use_ssim=True)
    
    # Display results
    print(f"\n📊 Identification Results:")
    print(f"Success: {results['success']}")
    print(f"Processing Time: {results['processing_time']:.2f}s")
    
    if results['best_match']:
        match = results['best_match']
        print(f"\n🏆 Best Match:")
        print(f"Name: {match['name']}")
        print(f"Set: {match['set_code']} #{match['collector_number']}")
        print(f"Confidence: {match['confidence']:.3f}")
        print(f"Match Type: {match['match_type']}")
        
        if 'distances' in match:
            print(f"Hash Distances: {match['distances']}")
        
        if 'ssim_score' in match:
            print(f"SSIM Score: {match['ssim_score']:.3f}")
        
        if 'rotation' in match:
            print(f"Rotation: {match['rotation']}°")
    
    if len(results['matches']) > 1:
        print(f"\n📋 Top Matches:")
        for i, match in enumerate(results['matches'][:5]):
            print(f"{i+1}. {match['name']} ({match['set_code']}) - {match['confidence']:.3f}")
    
    return 0

if __name__ == '__main__':
    exit(main())