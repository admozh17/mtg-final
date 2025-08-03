#!/usr/bin/env python3
"""
Improved Hash Matcher - Combines ORB features with statistical hash matching
Uses ORB features as primary method, falls back to perceptual hashing when needed
Dramatically improved accuracy over pure perceptual hashing approach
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
import time
from orb_matcher import ORBFeatureMatcher

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ImprovedHashMatcher:
    """Advanced card matcher combining ORB features with perceptual hashing fallback"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        
        # Initialize ORB matcher (primary method)
        self.orb_matcher = ORBFeatureMatcher(db_path)
        
        # Perceptual hashing configuration (fallback method)
        self.hash_distance_threshold = 15  # More strict than before
        self.hash_size = 32
        
        # Matching strategy parameters
        self.min_orb_confidence = 0.6   # Minimum confidence to trust ORB result
        self.max_orb_candidates = 30    # Maximum candidates for ORB matching
        self.enable_statistical_fallback = True
        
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
                    WHERE c.name LIKE ?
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
    
    def find_hash_matches_targeted(self, query_image: np.ndarray, candidate_cards: List[Dict], 
                                 max_matches: int = 5) -> List[Dict]:
        """Find hash matches among a specific set of candidate cards"""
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
            
            # More strict threshold for targeted matching
            if min_distance <= self.hash_distance_threshold:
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
                    'match_type': 'hash_targeted'
                }
                
                matches.append(match)
        
        # Sort by combined confidence
        matches.sort(key=lambda x: x['confidence'], reverse=True)
        
        elapsed = time.time() - start_time
        logger.info(f"Targeted hash matching completed in {elapsed:.2f}s, found {len(matches)} matches")
        
        return matches[:max_matches]
    
    def find_hash_matches_statistical(self, query_hashes: Dict[str, str], sample_size: int = 1500) -> List[Dict]:
        """Statistical hash matching as fallback (improved version)"""
        logger.info("Finding hash matches using improved statistical approach...")
        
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
        
        # Sort by distance to find the best matches
        card_data.sort(key=lambda x: x['distance'])
        
        # More conservative statistical approach
        best_distances = [card['distance'] for card in card_data[:10]]  # Top 10
        worst_distances = all_distances[-100:]  # Bottom 100
        
        # Calculate thresholds
        best_mean = np.mean(best_distances)
        worst_mean = np.mean(worst_distances)
        threshold = best_mean + (worst_mean - best_mean) * 0.3  # More conservative
        
        logger.info(f"Statistical analysis: best_mean={best_mean:.1f}, worst_mean={worst_mean:.1f}, threshold={threshold:.1f}")
        
        # Find all matches that meet the statistical criteria
        matches = []
        for card in card_data:
            if card['distance'] <= threshold:
                # More conservative confidence calculation
                confidence = max(0.0, (worst_mean - card['distance']) / (worst_mean - best_mean))
                confidence = min(confidence * 0.8, 0.9)  # Cap at 0.9 for statistical matches
                
                match = {
                    'card_id': card['card_id'],
                    'name': card['name'],
                    'set_code': card['set_code'],
                    'collector_number': card['collector_number'],
                    'image_uris': card['image_uris'],
                    'confidence': confidence,
                    'distance': card['distance'],
                    'match_type': 'hash_statistical'
                }
                
                matches.append(match)
        
        logger.info(f"Found {len(matches)} statistical matches")
        return matches[:10]  # Return top 10 matches
    
    def identify_card(self, card_image: np.ndarray, card_name: str = None, use_ssim: bool = False) -> Dict:
        """Main entry point for improved card identification"""
        logger.info("Starting improved card identification...")
        start_time = time.time()
        
        result = {
            'success': False,
            'best_match': None,
            'all_matches': [],
            'total_time': 0.0,
            'method_used': 'none'
        }
        
        try:
            # Strategy 1: ORB feature matching (if card name available)
            if card_name:
                logger.info(f"Strategy 1: ORB feature matching with card name '{card_name}'")
                orb_result = self.orb_matcher.identify_card(card_image, card_name)
                
                if (orb_result['success'] and 
                    orb_result['best_match'] and 
                    orb_result['best_match']['confidence'] >= self.min_orb_confidence):
                    
                    result['success'] = True
                    result['best_match'] = orb_result['best_match']
                    result['all_matches'] = orb_result['all_matches']
                    result['method_used'] = 'orb_features'
                    result['total_time'] = time.time() - start_time
                    
                    logger.info(f"ORB matching successful: {result['best_match']['name']} "
                              f"(confidence: {result['best_match']['confidence']:.3f})")
                    return result
                else:
                    logger.info("ORB matching did not produce high-confidence results")
            
            # Strategy 2: Targeted hash matching (if card name available)
            if card_name:
                logger.info(f"Strategy 2: Targeted hash matching with card name '{card_name}'")
                candidates = self.find_cards_by_name(card_name, limit=self.max_orb_candidates)
                
                if candidates:
                    hash_matches = self.find_hash_matches_targeted(card_image, candidates, max_matches=5)
                    
                    if hash_matches and hash_matches[0]['confidence'] >= 0.7:
                        result['success'] = True
                        result['best_match'] = hash_matches[0]
                        result['all_matches'] = hash_matches
                        result['method_used'] = 'hash_targeted'
                        result['total_time'] = time.time() - start_time
                        
                        logger.info(f"Targeted hash matching successful: {result['best_match']['name']} "
                                  f"(confidence: {result['best_match']['confidence']:.3f})")
                        return result
                    else:
                        logger.info("Targeted hash matching did not produce high-confidence results")
            
            # Strategy 3: Statistical hash matching fallback
            if self.enable_statistical_fallback:
                logger.info("Strategy 3: Statistical hash matching fallback")
                
                # Calculate hashes for query image
                query_hashes = {}
                for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
                    query_hashes[hash_type] = self.calculate_card_hash(card_image, hash_type)
                
                if any(query_hashes.values()):
                    statistical_matches = self.find_hash_matches_statistical(query_hashes, sample_size=1500)
                    
                    if statistical_matches:
                        result['success'] = True
                        result['best_match'] = statistical_matches[0]
                        result['all_matches'] = statistical_matches
                        result['method_used'] = 'hash_statistical'
                        
                        logger.info(f"Statistical hash matching: {result['best_match']['name']} "
                                  f"(confidence: {result['best_match']['confidence']:.3f})")
                    else:
                        logger.info("Statistical hash matching found no confident matches")
                else:
                    logger.warning("Failed to calculate hashes for statistical matching")
            
        except Exception as e:
            logger.error(f"Card identification failed: {e}")
            result['error'] = str(e)
        
        result['total_time'] = time.time() - start_time
        logger.info(f"Card identification completed in {result['total_time']:.2f}s using {result['method_used']}")
        
        return result

def main():
    """Test the improved hash matcher"""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python improved_hash_matcher.py <card_image_path> [card_name]")
        return 1
    
    image_path = sys.argv[1]
    card_name = sys.argv[2] if len(sys.argv) > 2 else None
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Identifying card in {image_path}...")
    if card_name:
        print(f"Using card name hint: '{card_name}'")
    
    # Match card
    matcher = ImprovedHashMatcher()
    results = matcher.identify_card(image, card_name)
    
    # Display results
    print(f"\\n📊 Improved Identification Results:")
    print(f"Success: {results['success']}")
    print(f"Method Used: {results['method_used']}")
    print(f"Processing Time: {results['total_time']:.2f}s")
    
    if results['best_match']:
        match = results['best_match']
        print(f"\\n🏆 Best Match:")
        print(f"Name: {match['name']}")
        print(f"Set: {match['set_code']} #{match['collector_number']}")
        print(f"Confidence: {match['confidence']:.3f}")
        print(f"Match Type: {match['match_type']}")
        
        # Show method-specific details
        if 'num_matches' in match:
            print(f"Feature Matches: {match['num_matches']}")
            print(f"Geometric Inliers: {match['inliers']}")
        elif 'hash_confidence' in match:
            print(f"Hash Confidence: {match['hash_confidence']:.3f}")
            print(f"Name Similarity: {match['name_similarity']:.3f}")
        elif 'distance' in match:
            print(f"Hash Distance: {match['distance']:.1f}")
    
    if len(results['all_matches']) > 1:
        print(f"\\n📋 Top Matches:")
        for i, match in enumerate(results['all_matches'][:5]):
            print(f"{i+1}. {match['name']} ({match['set_code']}) - {match['confidence']:.3f}")
    
    return 0

if __name__ == '__main__':
    exit(main())