#!/usr/bin/env python3
"""
Optimized Hash Matcher - Efficient perceptual hash-based card identification
Uses streaming database queries to handle large datasets without memory issues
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
    """Match cards using perceptual hashes with streaming database queries"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        self.hash_distance_threshold = 20  # Hamming distance threshold (more lenient)
        self.ssim_threshold = 0.7  # SSIM similarity threshold
        self.hash_size = 32  # Hash size for perceptual hashing
        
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
    
    def calculate_hash_distance(self, hash1: str, hash2: str) -> float:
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
    
    def find_hash_matches_statistical(self, query_hashes: Dict[str, str], sample_size: int = 1000) -> List[Dict]:
        """Find hash matches using statistical analysis with 4 standard deviations rule"""
        logger.info("Finding hash matches using statistical approach...")
        
        all_distances = []
        card_data = []
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Sample random cards for statistical analysis
            query = '''
                SELECT c.id, c.name, c.set_code, c.collector_number, c.image_uris,
                       vf.phash, vf.dhash, vf.ahash, vf.whash
                FROM cards c
                JOIN visual_features vf ON c.id = vf.card_id
                WHERE vf.phash IS NOT NULL AND vf.phash != ''
                ORDER BY RANDOM()
                LIMIT ?
            '''
            
            cursor.execute(query, (sample_size,))
            rows = cursor.fetchall()
            
            logger.info(f"Processing {len(rows)} cards for statistical matching")
            
            # Calculate distances for all cards
            for row in rows:
                card_id, name, set_code, collector_number, image_uris, phash, dhash, ahash, whash = row
                
                # Calculate primary hash distance (phash is most reliable)
                if query_hashes['phash'] and phash:
                    try:
                        distance = self.calculate_hash_distance(query_hashes['phash'], phash)
                        
                        all_distances.append(distance)
                        card_data.append({
                            'card_id': card_id,
                            'name': name,
                            'set_code': set_code,
                            'collector_number': collector_number,
                            'image_uris': json.loads(image_uris) if image_uris else {},
                            'distance': distance
                        })
                    except:
                        continue
        
        if len(all_distances) < 10:
            logger.warning("Not enough valid distances for statistical analysis")
            return []
        
        # Sort by distance to find the best match
        card_data.sort(key=lambda x: x['distance'])
        best_distance = card_data[0]['distance']
        
        # Calculate statistics (excluding the best match)
        other_distances = all_distances[1:] if len(all_distances) > 1 else all_distances
        mean_distance = np.mean(other_distances)
        std_distance = np.std(other_distances)
        
        # Apply 3 standard deviations rule (more lenient than 4)
        threshold = mean_distance - 3 * std_distance
        
        logger.info(f"Statistical analysis: best={best_distance:.1f}, mean={mean_distance:.1f}, std={std_distance:.1f}, threshold={threshold:.1f}")
        
        # Find all matches that meet the statistical criteria
        matches = []
        for card in card_data:
            if card['distance'] <= threshold:
                # Calculate confidence score (distance from mean normalized by 3*std)
                if std_distance > 0:
                    confidence = max(0.0, (mean_distance - card['distance']) / (3 * std_distance))
                else:
                    confidence = 1.0 if card['distance'] == best_distance else 0.0
                
                match = {
                    'card_id': card['card_id'],
                    'name': card['name'],
                    'set_code': card['set_code'],
                    'collector_number': card['collector_number'],
                    'image_uris': card['image_uris'],
                    'confidence': min(confidence, 1.0),
                    'distance': card['distance'],
                    'match_type': 'hash'
                }
                
                matches.append(match)
        
        # If no statistical matches found, include best match if it's reasonable
        if len(matches) == 0 and best_distance < mean_distance - std_distance:
            logger.info(f"No statistical matches, but best match ({best_distance:.1f}) is better than mean-1std ({mean_distance - std_distance:.1f})")
            best_card = card_data[0]
            confidence = max(0.1, (mean_distance - best_distance) / (2 * std_distance))
            
            match = {
                'card_id': best_card['card_id'],
                'name': best_card['name'],
                'set_code': best_card['set_code'],
                'collector_number': best_card['collector_number'],
                'image_uris': best_card['image_uris'],
                'confidence': min(confidence, 0.8),  # Cap at 0.8 for fallback matches
                'distance': best_card['distance'],
                'match_type': 'hash'
            }
            matches.append(match)
        
        logger.info(f"Found {len(matches)} matches (statistical + fallback)")
        return matches[:5]  # Return top 5 matches
    
    def find_cards_by_name(self, card_name: str, limit: int = 100) -> List[Dict]:
        """Find cards by name using database search"""
        logger.info(f"Searching for cards matching name: '{card_name}'")
        
        matches = []
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Search for cards with similar names (fuzzy matching)
            search_patterns = [
                card_name,  # Exact match
                f"{card_name}%",  # Starts with
                f"%{card_name}%",  # Contains
            ]
            
            # Add partial matches for multi-word names
            if ' ' in card_name:
                words = card_name.split()
                for word in words:
                    if len(word) > 3:  # Only use significant words
                        search_patterns.append(f"%{word}%")
            
            for pattern in search_patterns:
                query = '''
                    SELECT c.id, c.name, c.set_code, c.collector_number, c.image_uris,
                           vf.phash, vf.dhash, vf.ahash, vf.whash
                    FROM cards c
                    LEFT JOIN visual_features vf ON c.id = vf.card_id
                    WHERE c.name LIKE ? AND vf.phash IS NOT NULL
                    ORDER BY 
                        CASE 
                            WHEN c.name = ? THEN 1  -- Exact match first
                            WHEN c.name LIKE ? THEN 2  -- Starts with second
                            ELSE 3  -- Contains last
                        END,
                        c.released_at DESC
                    LIMIT ?
                '''
                
                cursor.execute(query, (pattern, card_name, f"{card_name}%", limit))
                rows = cursor.fetchall()
                
                for row in rows:
                    card_id, name, set_code, collector_number, image_uris, phash, dhash, ahash, whash = row
                    
                    # Calculate name similarity score
                    similarity = self.calculate_name_similarity(card_name, name)
                    
                    if similarity > 0.3:  # Only include reasonably similar names
                        match = {
                            'card_id': card_id,
                            'name': name,
                            'set_code': set_code,
                            'collector_number': collector_number,
                            'image_uris': json.loads(image_uris) if image_uris else {},
                            'hashes': {
                                'phash': phash,
                                'dhash': dhash,
                                'ahash': ahash,
                                'whash': whash
                            },
                            'name_similarity': similarity,
                            'match_type': 'name_search'
                        }
                        
                        # Avoid duplicates
                        if not any(m['card_id'] == card_id for m in matches):
                            matches.append(match)
                
                # Stop if we have enough good matches
                if len(matches) >= limit:
                    break
        
        # Sort by name similarity
        matches.sort(key=lambda x: x['name_similarity'], reverse=True)
        
        logger.info(f"Found {len(matches)} cards matching name '{card_name}'")
        return matches[:limit]
    
    def calculate_name_similarity(self, name1: str, name2: str) -> float:
        """Calculate similarity between two card names"""
        if not name1 or not name2:
            return 0.0
        
        name1_lower = name1.lower().strip()
        name2_lower = name2.lower().strip()
        
        # Exact match
        if name1_lower == name2_lower:
            return 1.0
        
        # Starts with
        if name2_lower.startswith(name1_lower) or name1_lower.startswith(name2_lower):
            return 0.9
        
        # Contains
        if name1_lower in name2_lower or name2_lower in name1_lower:
            return 0.7
        
        # Word overlap
        words1 = set(name1_lower.split())
        words2 = set(name2_lower.split())
        
        if words1 and words2:
            overlap = len(words1.intersection(words2))
            total_words = len(words1.union(words2))
            return overlap / total_words
        
        return 0.0
    
    def find_hash_matches(self, query_image: np.ndarray, max_matches: int = 10) -> List[Dict]:
        """Find cards with similar perceptual hashes using streaming approach"""
        logger.info("Finding hash matches...")
        start_time = time.time()
        
        # Calculate hashes for query image
        query_hashes = {}
        for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
            query_hashes[hash_type] = self.calculate_card_hash(query_image, hash_type)
        
        if not any(query_hashes.values()):
            logger.warning("Failed to calculate hashes for query image")
            return []
        
        # Use statistical approach with random sampling
        matches = self.find_hash_matches_statistical(query_hashes, sample_size=2000)
        
        elapsed = time.time() - start_time
        logger.info(f"Hash matching completed in {elapsed:.2f}s")
        
        return matches[:max_matches]
    
    def find_hash_matches_targeted(self, query_image: np.ndarray, candidate_cards: List[Dict], max_matches: int = 5) -> List[Dict]:
        """Find hash matches among a specific set of candidate cards (much faster)"""
        logger.info(f"Finding hash matches among {len(candidate_cards)} candidate cards...")
        start_time = time.time()
        
        # Calculate hashes for query image
        query_hashes = {}
        for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
            query_hashes[hash_type] = self.calculate_card_hash(query_image, hash_type)
        
        if not any(query_hashes.values()):
            logger.warning("Failed to calculate hashes for query image")
            return []
        
        matches = []
        
        # Compare against candidate cards only
        for candidate in candidate_cards:
            card_hashes = candidate.get('hashes', {})
            
            # Calculate distances for each hash type
            distances = {}
            valid_hashes = 0
            
            for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
                if query_hashes[hash_type] and card_hashes.get(hash_type):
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
            
            # More lenient threshold for targeted matching
            if min_distance <= 25:  # Higher threshold since we're comparing fewer cards
                # Combine hash confidence with name similarity
                hash_confidence = max(0.0, 1.0 - (avg_distance / 32.0))
                name_similarity = candidate.get('name_similarity', 0.0)
                
                # Weighted combination: 70% hash, 30% name similarity
                combined_confidence = (hash_confidence * 0.7) + (name_similarity * 0.3)
                
                match = {
                    'card_id': candidate['card_id'],
                    'name': candidate['name'],
                    'set_code': candidate['set_code'],
                    'collector_number': candidate['collector_number'],
                    'image_uris': candidate['image_uris'],
                    'confidence': combined_confidence,
                    'hash_confidence': hash_confidence,
                    'name_similarity': name_similarity,
                    'avg_distance': avg_distance,
                    'min_distance': min_distance,
                    'distances': distances,
                    'match_type': 'hybrid'
                }
                
                matches.append(match)
        
        # Sort by combined confidence
        matches.sort(key=lambda x: x['confidence'], reverse=True)
        
        elapsed = time.time() - start_time
        logger.info(f"Targeted hash matching completed in {elapsed:.2f}s, found {len(matches)} matches")
        
        return matches[:max_matches]
    
    def identify_card(self, card_image: np.ndarray, use_ssim: bool = False) -> Dict:
        """Main entry point for card identification"""
        logger.info("Starting card identification...")
        start_time = time.time()
        
        # Try with different rotations
        rotations = [0, 90, 180, 270]
        all_matches = []
        
        logger.info("Trying card matching with rotations...")
        
        for rotation in rotations:
            logger.info(f"Trying rotation: {rotation}°")
            
            # Rotate image if needed
            if rotation == 0:
                rotated_image = card_image
            else:
                rotated_image = rotate(card_image, rotation, reshape=True)
                rotated_image = rotated_image.astype(np.uint8)
            
            # Find hash matches
            hash_matches = self.find_hash_matches(rotated_image, max_matches=10)
            
            if hash_matches:
                logger.info(f"Found {len(hash_matches)} matches at rotation {rotation}°")
                
                # Add rotation info to matches
                for match in hash_matches:
                    match['rotation'] = rotation
                    match['confidence'] *= 1.0 - (rotation / 360.0 * 0.1)  # Slight penalty for rotation
                
                all_matches.extend(hash_matches)
        
        if not all_matches:
            logger.info("No hash matches found")
            return {
                'success': False,
                'best_match': None,
                'all_matches': [],
                'total_time': time.time() - start_time
            }
        
        # Sort all matches by confidence
        all_matches.sort(key=lambda x: x['confidence'], reverse=True)
        best_match = all_matches[0]
        
        result = {
            'success': True,
            'best_match': best_match,
            'all_matches': all_matches[:5],  # Top 5 matches
            'total_time': time.time() - start_time
        }
        
        logger.info(f"Card identification completed in {result['total_time']:.2f}s")
        logger.info(f"Best match: {best_match['name']} ({best_match['set_code']}) - confidence: {best_match['confidence']:.3f}")
        
        return result