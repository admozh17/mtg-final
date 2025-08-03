#!/usr/bin/env python3
"""
Statistical Hash Matcher - Based on proven magic_card_detector approach
Uses statistical analysis of perceptual hash distances with rotation support
"""

import cv2
import numpy as np
import sqlite3
import json
import logging
from typing import List, Dict, Optional, Tuple
import imagehash
from PIL import Image
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class StatisticalHashMatcher:
    """Statistical hash matching with rotation support"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        self.hash_functions = {
            'phash': imagehash.phash,
            'dhash': imagehash.dhash,
            'ahash': imagehash.average_hash,
            'whash': imagehash.whash
        }
        
        # Statistical analysis parameters
        self.statistical_threshold_factor = 2.0  # Use mean - 2*std as threshold
        self.rotation_angles = [0, 90, 180, 270]  # 4 orientations
        self.max_candidates = 1000  # Limit database queries
        
    def compute_card_hashes(self, image: np.ndarray) -> Dict[str, List[str]]:
        """Compute perceptual hashes for all 4 rotations"""
        try:
            # Convert to PIL Image
            if len(image.shape) == 3:
                pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            else:
                pil_image = Image.fromarray(image)
            
            rotation_hashes = {}
            
            for angle in self.rotation_angles:
                # Rotate image
                if angle == 0:
                    rotated_image = pil_image
                else:
                    rotated_image = pil_image.rotate(angle, expand=True)
                
                # Compute all hash types for this rotation
                angle_hashes = {}
                for hash_name, hash_func in self.hash_functions.items():
                    try:
                        hash_value = str(hash_func(rotated_image))
                        angle_hashes[hash_name] = hash_value
                    except Exception as e:
                        logger.warning(f"Failed to compute {hash_name} for angle {angle}: {e}")
                        angle_hashes[hash_name] = None
                
                rotation_hashes[angle] = angle_hashes
            
            return rotation_hashes
            
        except Exception as e:
            logger.error(f"Failed to compute card hashes: {e}")
            return {}
    
    def get_candidate_cards(self, card_name: Optional[str] = None) -> List[Dict]:
        """Get candidate cards from database with optional name filtering"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                if card_name and len(card_name.strip()) > 2:
                    # Name-based filtering for faster lookup
                    query = '''
                        SELECT id, name, set_code, collector_number, phash, dhash, ahash, whash,
                               image_uris, colors, color_identity, mana_cost, type_line
                        FROM cards 
                        WHERE (phash IS NOT NULL OR dhash IS NOT NULL OR ahash IS NOT NULL OR whash IS NOT NULL)
                        AND name LIKE ?
                        ORDER BY name
                        LIMIT ?
                    '''
                    cursor.execute(query, (f'%{card_name.strip()}%', self.max_candidates))
                else:
                    # Get all cards with hashes
                    query = '''
                        SELECT id, name, set_code, collector_number, phash, dhash, ahash, whash,
                               image_uris, colors, color_identity, mana_cost, type_line
                        FROM cards 
                        WHERE (phash IS NOT NULL OR dhash IS NOT NULL OR ahash IS NOT NULL OR whash IS NOT NULL)
                        ORDER BY RANDOM()
                        LIMIT ?
                    '''
                    cursor.execute(query, (self.max_candidates,))
                
                rows = cursor.fetchall()
                
                candidates = []
                for row in rows:
                    card_id, name, set_code, collector_number, phash, dhash, ahash, whash, image_uris, colors, color_identity, mana_cost, type_line = row
                    
                    candidate = {
                        'card_id': card_id,
                        'name': name,
                        'set_code': set_code,
                        'collector_number': collector_number,
                        'hashes': {
                            'phash': phash,
                            'dhash': dhash,
                            'ahash': ahash,
                            'whash': whash
                        },
                        'image_uris': json.loads(image_uris) if image_uris else {},
                        'colors': json.loads(colors) if colors else [],
                        'color_identity': json.loads(color_identity) if color_identity else [],
                        'mana_cost': mana_cost or '',
                        'type_line': type_line or ''
                    }
                    candidates.append(candidate)
                
                logger.info(f"Retrieved {len(candidates)} candidate cards from database")
                return candidates
                
        except Exception as e:
            logger.error(f"Database query failed: {e}")
            return []
    
    def calculate_hash_distance(self, hash1: str, hash2: str) -> int:
        """Calculate Hamming distance between two hashes"""
        try:
            if not hash1 or not hash2 or len(hash1) != len(hash2):
                return float('inf')
            
            return sum(c1 != c2 for c1, c2 in zip(hash1, hash2))
        except:
            return float('inf')
    
    def find_best_matches_statistical(self, query_hashes: Dict[str, List[str]], 
                                    candidates: List[Dict]) -> List[Dict]:
        """
        Find best matches using statistical analysis of hash distances
        Based on magic_card_detector's statistical approach
        """
        all_matches = []
        
        # For each hash type
        for hash_type in self.hash_functions.keys():
            logger.info(f"Analyzing {hash_type} distances...")
            
            hash_distances = []
            
            # Calculate distances for all rotation/candidate combinations
            for candidate in candidates:
                candidate_hash = candidate['hashes'].get(hash_type)
                if not candidate_hash:
                    continue
                
                best_rotation_distance = float('inf')
                best_rotation_angle = 0
                
                # Try all rotations of the query image
                for angle in self.rotation_angles:
                    if angle in query_hashes and hash_type in query_hashes[angle]:
                        query_hash = query_hashes[angle][hash_type]
                        if query_hash:
                            distance = self.calculate_hash_distance(query_hash, candidate_hash)
                            if distance < best_rotation_distance:
                                best_rotation_distance = distance
                                best_rotation_angle = angle
                
                if best_rotation_distance != float('inf'):
                    match_info = {
                        'candidate': candidate,
                        'distance': best_rotation_distance,
                        'rotation': best_rotation_angle,
                        'hash_type': hash_type
                    }
                    hash_distances.append(match_info)
            
            if not hash_distances:
                continue
            
            # Statistical analysis
            distances = [m['distance'] for m in hash_distances]
            mean_distance = np.mean(distances)
            std_distance = np.std(distances)
            
            # Calculate statistical threshold (mean - factor * std)
            statistical_threshold = max(0, mean_distance - self.statistical_threshold_factor * std_distance)
            
            logger.info(f"{hash_type}: mean={mean_distance:.1f}, std={std_distance:.1f}, "
                       f"threshold={statistical_threshold:.1f}")
            
            # Find matches below statistical threshold
            statistical_matches = [
                m for m in hash_distances 
                if m['distance'] <= statistical_threshold
            ]
            
            logger.info(f"{hash_type}: {len(statistical_matches)} matches below statistical threshold")
            
            # Add to all matches with scoring
            for match in statistical_matches:
                # Calculate confidence based on how far below threshold
                if statistical_threshold > 0:
                    confidence = max(0, 1.0 - (match['distance'] / statistical_threshold))
                else:
                    confidence = 1.0 if match['distance'] == 0 else 0.5
                
                match_result = {
                    'card_id': match['candidate']['card_id'],
                    'name': match['candidate']['name'],
                    'set_code': match['candidate']['set_code'],
                    'collector_number': match['candidate']['collector_number'],
                    'image_uris': match['candidate']['image_uris'],
                    'colors': match['candidate']['colors'],
                    'color_identity': match['candidate']['color_identity'],
                    'mana_cost': match['candidate']['mana_cost'],
                    'type_line': match['candidate']['type_line'],
                    'distance': match['distance'],
                    'rotation': match['rotation'],
                    'hash_type': match['hash_type'],
                    'confidence': confidence,
                    'statistical_threshold': statistical_threshold,
                    'mean_distance': mean_distance,
                    'std_distance': std_distance,
                    'match_type': f'statistical_{hash_type}'
                }
                all_matches.append(match_result)
        
        return all_matches
    
    def consolidate_matches(self, matches: List[Dict]) -> List[Dict]:
        """Consolidate matches by card, combining evidence from different hash types"""
        if not matches:
            return []
        
        # Group by card
        card_matches = {}
        for match in matches:
            card_key = f"{match['card_id']}_{match['set_code']}_{match['collector_number']}"
            
            if card_key not in card_matches:
                card_matches[card_key] = {
                    'card_id': match['card_id'],
                    'name': match['name'],
                    'set_code': match['set_code'],
                    'collector_number': match['collector_number'],
                    'image_uris': match['image_uris'],
                    'colors': match['colors'],
                    'color_identity': match['color_identity'],
                    'mana_cost': match['mana_cost'],
                    'type_line': match['type_line'],
                    'hash_evidences': [],
                    'best_distance': float('inf'),
                    'best_rotation': 0,
                    'best_hash_type': None,
                    'total_confidence': 0.0,
                    'evidence_count': 0
                }
            
            card_match = card_matches[card_key]
            card_match['hash_evidences'].append(match)
            card_match['total_confidence'] += match['confidence']
            card_match['evidence_count'] += 1
            
            # Track best individual match
            if match['distance'] < card_match['best_distance']:
                card_match['best_distance'] = match['distance']
                card_match['best_rotation'] = match['rotation']
                card_match['best_hash_type'] = match['hash_type']
        
        # Calculate final scores
        consolidated_matches = []
        for card_match in card_matches.values():
            # Average confidence across hash types
            avg_confidence = card_match['total_confidence'] / card_match['evidence_count']
            
            # Bonus for multiple hash type agreement
            evidence_bonus = min(0.2, (card_match['evidence_count'] - 1) * 0.05)
            final_confidence = min(1.0, avg_confidence + evidence_bonus)
            
            final_match = {
                'card_id': card_match['card_id'],
                'name': card_match['name'],
                'set_code': card_match['set_code'],
                'collector_number': card_match['collector_number'],
                'image_uris': card_match['image_uris'],
                'colors': card_match['colors'],
                'color_identity': card_match['color_identity'],
                'mana_cost': card_match['mana_cost'],
                'type_line': card_match['type_line'],
                'confidence': final_confidence,
                'distance': card_match['best_distance'],
                'rotation': card_match['best_rotation'],
                'hash_type': card_match['best_hash_type'],
                'evidence_count': card_match['evidence_count'],
                'match_type': 'statistical_consolidated'
            }
            consolidated_matches.append(final_match)
        
        # Sort by confidence
        consolidated_matches.sort(key=lambda x: x['confidence'], reverse=True)
        
        return consolidated_matches
    
    def identify_card(self, image: np.ndarray, card_name: Optional[str] = None) -> Dict:
        """Identify card using statistical hash matching"""
        logger.info("Starting statistical hash identification...")
        start_time = time.time()
        
        result = {
            'success': False,
            'method_used': 'statistical_hash',
            'best_match': None,
            'all_matches': [],
            'processing_time': 0.0,
            'query_rotations': len(self.rotation_angles),
            'candidates_analyzed': 0
        }
        
        try:
            # Compute hashes for all rotations
            logger.info("Computing query image hashes for all rotations...")
            query_hashes = self.compute_card_hashes(image)
            
            if not query_hashes:
                logger.error("Failed to compute query hashes")
                result['processing_time'] = time.time() - start_time
                return result
            
            # Get candidate cards
            logger.info("Retrieving candidate cards from database...")
            candidates = self.get_candidate_cards(card_name)
            result['candidates_analyzed'] = len(candidates)
            
            if not candidates:
                logger.error("No candidate cards found")
                result['processing_time'] = time.time() - start_time
                return result
            
            # Find matches using statistical analysis
            logger.info("Performing statistical hash analysis...")
            matches = self.find_best_matches_statistical(query_hashes, candidates)
            
            if not matches:
                logger.info("No statistical matches found")
                result['processing_time'] = time.time() - start_time
                return result
            
            # Consolidate matches
            logger.info("Consolidating matches...")
            consolidated_matches = self.consolidate_matches(matches)
            
            if consolidated_matches:
                result['success'] = True
                result['best_match'] = consolidated_matches[0]
                result['all_matches'] = consolidated_matches[:10]  # Top 10
                
                best = consolidated_matches[0]
                logger.info(f"✅ Statistical identification successful!")
                logger.info(f"   Best match: {best['name']} ({best['set_code']} #{best['collector_number']})")
                logger.info(f"   Confidence: {best['confidence']:.3f}")
                logger.info(f"   Distance: {best['distance']}")
                logger.info(f"   Rotation: {best['rotation']}°")
                logger.info(f"   Hash type: {best['hash_type']}")
                logger.info(f"   Evidence: {best['evidence_count']} hash types")
            
        except Exception as e:
            logger.error(f"Statistical hash identification failed: {e}")
            result['error'] = str(e)
        
        result['processing_time'] = time.time() - start_time
        return result

def main():
    """Test the statistical hash matcher"""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python statistical_hash_matcher.py <image_path> [card_name]")
        return 1
    
    image_path = sys.argv[1]
    card_name = sys.argv[2] if len(sys.argv) > 2 else None
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Testing statistical hash matching on {image_path}...")
    if card_name:
        print(f"   Using card name hint: '{card_name}'")
    
    # Test the matcher
    matcher = StatisticalHashMatcher()
    result = matcher.identify_card(image, card_name)
    
    print(f"\n📊 Results:")
    print(f"   Success: {result['success']}")
    print(f"   Method: {result['method_used']}")
    print(f"   Candidates analyzed: {result['candidates_analyzed']}")
    print(f"   Processing time: {result['processing_time']:.2f}s")
    
    if result['success'] and result['best_match']:
        match = result['best_match']
        print(f"\n🎯 Best Match:")
        print(f"   Name: {match['name']}")
        print(f"   Set: {match['set_code']} #{match['collector_number']}")
        print(f"   Confidence: {match['confidence']:.3f}")
        print(f"   Distance: {match['distance']}")
        print(f"   Rotation: {match['rotation']}°")
        print(f"   Hash type: {match['hash_type']}")
        print(f"   Evidence count: {match['evidence_count']}")
        
        if len(result['all_matches']) > 1:
            print(f"\n📋 Top {min(5, len(result['all_matches']))} matches:")
            for i, match in enumerate(result['all_matches'][:5]):
                print(f"   {i+1}. {match['name']} ({match['set_code']}) - {match['confidence']:.3f}")
    else:
        print("❌ No matches found")
        if 'error' in result:
            print(f"   Error: {result['error']}")
    
    return 0 if result['success'] else 1

if __name__ == '__main__':
    exit(main())