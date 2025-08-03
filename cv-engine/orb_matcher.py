#!/usr/bin/env python3
"""
ORB Feature Matcher - Advanced feature-based card identification
Uses ORB (Oriented FAST and Rotated BRIEF) features for robust card matching
Much more accurate than perceptual hashing for trading cards
"""

import cv2
import numpy as np
import sqlite3
import logging
import json
import time
from typing import List, Dict, Tuple, Optional
import pickle
import os
from pathlib import Path

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ORBFeatureMatcher:
    """Advanced ORB feature-based card identification system"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        
        # ORB detector configuration
        self.orb = cv2.ORB_create(
            nfeatures=2000,      # Maximum number of features to extract
            scaleFactor=1.2,     # Pyramid decimation ratio
            nlevels=8,           # Number of pyramid levels
            edgeThreshold=31,    # Size of border where features are not detected
            firstLevel=0,        # Level of pyramid to put source image to
            WTA_K=2,            # Number of points that produce each element of oriented BRIEF descriptor
            scoreType=cv2.ORB_HARRIS_SCORE,  # Harris corner detector for ranking features
            patchSize=31,        # Size of patch used by oriented BRIEF descriptor
            fastThreshold=20     # Fast threshold for corner detection
        )
        
        # FLANN matcher configuration for fast nearest neighbor search
        FLANN_INDEX_LSH = 6
        index_params = dict(
            algorithm=FLANN_INDEX_LSH,
            table_number=12,    # Number of hash tables (12 is good for ORB)
            key_size=20,        # Length of key in hash tables
            multi_probe_level=2  # Number of levels in hash table to probe
        )
        search_params = dict(checks=50)  # Number of times trees should be recursively traversed
        
        self.flann = cv2.FlannBasedMatcher(index_params, search_params)
        
        # Matching parameters
        self.lowe_ratio = 0.7          # Lowe's ratio test threshold
        self.min_match_count = 10      # Minimum matches for valid identification
        self.max_reprojection_error = 3.0  # RANSAC reprojection error threshold
        self.confidence = 0.99         # RANSAC confidence level
        
        # Feature cache
        self.feature_cache_path = Path('feature_cache.pkl')
        self.features_cache = {}
        self.load_feature_cache()
    
    def load_feature_cache(self):
        """Load pre-computed features from cache"""
        if self.feature_cache_path.exists():
            try:
                with open(self.feature_cache_path, 'rb') as f:
                    self.features_cache = pickle.load(f)
                logger.info(f"Loaded {len(self.features_cache)} cached features")
            except Exception as e:
                logger.warning(f"Failed to load feature cache: {e}")
                self.features_cache = {}
        else:
            logger.info("No feature cache found, will build from scratch")
    
    def save_feature_cache(self):
        """Save computed features to cache"""
        try:
            with open(self.feature_cache_path, 'wb') as f:
                pickle.dump(self.features_cache, f)
            logger.info(f"Saved {len(self.features_cache)} features to cache")
        except Exception as e:
            logger.error(f"Failed to save feature cache: {e}")
    
    def extract_features(self, image: np.ndarray) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Extract ORB features from an image"""
        try:
            # Convert to grayscale if needed
            if len(image.shape) == 3:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            else:
                gray = image.copy()
            
            # Apply preprocessing to enhance features
            # Histogram equalization for better contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
            
            # Extract keypoints and descriptors
            keypoints, descriptors = self.orb.detectAndCompute(gray, None)
            
            if descriptors is not None:
                logger.debug(f"Extracted {len(keypoints)} keypoints, {descriptors.shape[0]} descriptors")
                return keypoints, descriptors
            else:
                logger.warning("No features extracted from image")
                return None, None
                
        except Exception as e:
            logger.error(f"Feature extraction failed: {e}")
            return None, None
    
    def match_features(self, desc1: np.ndarray, desc2: np.ndarray) -> List[cv2.DMatch]:
        """Match features between two descriptor sets using FLANN"""
        try:
            if desc1 is None or desc2 is None or len(desc1) < 2 or len(desc2) < 2:
                return []
            
            # Ensure descriptors are in correct format for FLANN
            if desc1.dtype != np.uint8:
                desc1 = desc1.astype(np.uint8)
            if desc2.dtype != np.uint8:
                desc2 = desc2.astype(np.uint8)
            
            # Find matches using FLANN
            matches = self.flann.knnMatch(desc1, desc2, k=2)
            
            # Apply Lowe's ratio test to filter good matches
            good_matches = []
            for match_pair in matches:
                if len(match_pair) == 2:
                    m, n = match_pair
                    if m.distance < self.lowe_ratio * n.distance:
                        good_matches.append(m)
            
            return good_matches
            
        except Exception as e:
            logger.error(f"Feature matching failed: {e}")
            return []
    
    def geometric_verification(self, kp1: List, kp2: List, matches: List[cv2.DMatch]) -> Tuple[int, float]:
        """Apply geometric verification using RANSAC homography estimation"""
        try:
            if len(matches) < self.min_match_count:
                return 0, 0.0
            
            # Extract matched point coordinates
            src_pts = np.float32([kp1[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
            dst_pts = np.float32([kp2[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
            
            # Find homography using RANSAC
            homography, mask = cv2.findHomography(
                src_pts, dst_pts, 
                cv2.RANSAC, 
                self.max_reprojection_error,
                confidence=self.confidence
            )
            
            if homography is not None and mask is not None:
                inliers = np.sum(mask)
                inlier_ratio = inliers / len(matches)
                
                # Additional geometric consistency checks
                if inliers >= self.min_match_count:
                    # Check if homography is reasonable (not too distorted)
                    det = np.linalg.det(homography[:2, :2])
                    if 0.1 < abs(det) < 10.0:  # Reasonable scale change
                        return int(inliers), inlier_ratio
            
            return 0, 0.0
            
        except Exception as e:
            logger.warning(f"Geometric verification failed: {e}")
            return 0, 0.0
    
    def calculate_match_confidence(self, good_matches: List[cv2.DMatch], 
                                 inliers: int, inlier_ratio: float,
                                 total_features: int) -> float:
        """Calculate confidence score for a match"""
        if len(good_matches) == 0 or inliers == 0:
            return 0.0
        
        # Base confidence from number of good matches
        match_score = min(1.0, len(good_matches) / 50.0)  # Normalize to 50 good matches
        
        # Inlier ratio contribution
        geometric_score = inlier_ratio
        
        # Feature density score (more features = more reliable)
        density_score = min(1.0, total_features / 100.0)  # Normalize to 100 features
        
        # Average match distance (lower is better)
        avg_distance = np.mean([m.distance for m in good_matches])
        distance_score = max(0.0, 1.0 - (avg_distance / 100.0))  # Normalize to 100
        
        # Weighted combination
        confidence = (
            match_score * 0.3 +      # Number of matches
            geometric_score * 0.4 +   # Geometric consistency
            density_score * 0.2 +     # Feature density
            distance_score * 0.1      # Match quality
        )
        
        return min(1.0, confidence)
    
    def download_and_process_card_image(self, image_uris: Dict[str, str]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """Download and extract features from card image"""
        import requests
        from io import BytesIO
        
        try:
            # Try different image sizes (prefer normal, then large, then small)
            for size in ['normal', 'large', 'small']:
                if size in image_uris:
                    url = image_uris[size]
                    
                    # Check cache first
                    cache_key = f"features_{hash(url)}"
                    if cache_key in self.features_cache:
                        return self.features_cache[cache_key]
                    
                    # Download image
                    response = requests.get(url, timeout=10)
                    response.raise_for_status()
                    
                    # Convert to OpenCV image
                    image_array = np.frombuffer(response.content, np.uint8)
                    image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
                    
                    if image is not None:
                        # Extract features
                        keypoints, descriptors = self.extract_features(image)
                        
                        if descriptors is not None:
                            # Cache the features
                            self.features_cache[cache_key] = (keypoints, descriptors)
                            return keypoints, descriptors
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to download/process card image: {e}")
            return None
    
    def find_cards_by_name_with_features(self, card_name: str, limit: int = 50) -> List[Dict]:
        """Find cards by name that have processable images"""
        candidates = []
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Search for cards with similar names that have image URIs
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
                        SELECT id, name, set_code, collector_number, image_uris
                        FROM cards 
                        WHERE name LIKE ? AND image_uris IS NOT NULL AND image_uris != ''
                        ORDER BY 
                            CASE 
                                WHEN name = ? THEN 1  -- Exact match first
                                WHEN name LIKE ? THEN 2  -- Starts with second
                                ELSE 3  -- Contains last
                            END,
                            released_at DESC
                        LIMIT ?
                    '''
                    
                    cursor.execute(query, (pattern, card_name, f"{card_name}%", limit))
                    rows = cursor.fetchall()
                    
                    for row in rows:
                        card_id, name, set_code, collector_number, image_uris = row
                        
                        # Calculate name similarity
                        similarity = self.calculate_name_similarity(card_name, name)
                        
                        if similarity > 0.3:  # Only include reasonably similar names
                            try:
                                image_uris_dict = json.loads(image_uris) if image_uris else {}
                                
                                candidate = {
                                    'card_id': card_id,
                                    'name': name,
                                    'set_code': set_code,
                                    'collector_number': collector_number,
                                    'image_uris': image_uris_dict,
                                    'name_similarity': similarity,
                                    'match_type': 'name_search'
                                }
                                
                                # Avoid duplicates
                                if not any(c['card_id'] == card_id for c in candidates):
                                    candidates.append(candidate)
                            except (json.JSONDecodeError, TypeError):
                                continue
                    
                    # Stop if we have enough good matches
                    if len(candidates) >= limit:
                        break
            
            # Sort by name similarity
            candidates.sort(key=lambda x: x['name_similarity'], reverse=True)
            
            logger.info(f"Found {len(candidates)} cards with images matching name '{card_name}'")
            return candidates[:limit]
            
        except Exception as e:
            logger.error(f"Database search failed: {e}")
            return []
    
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
    
    def match_card_features(self, query_image: np.ndarray, candidate_cards: List[Dict], 
                          max_matches: int = 5) -> List[Dict]:
        """Match query image against candidate cards using ORB features"""
        logger.info(f"Matching features against {len(candidate_cards)} candidate cards...")
        start_time = time.time()
        
        # Extract features from query image
        query_kp, query_desc = self.extract_features(query_image)
        
        if query_desc is None:
            logger.warning("No features extracted from query image")
            return []
        
        matches = []
        
        for candidate in candidate_cards:
            try:
                # Download and extract features from candidate image
                card_features = self.download_and_process_card_image(candidate['image_uris'])
                
                if card_features is None:
                    continue
                
                card_kp, card_desc = card_features
                
                # Match features
                good_matches = self.match_features(query_desc, card_desc)
                
                if len(good_matches) >= self.min_match_count:
                    # Apply geometric verification
                    inliers, inlier_ratio = self.geometric_verification(query_kp, card_kp, good_matches)
                    
                    if inliers >= self.min_match_count:
                        # Calculate confidence score
                        confidence = self.calculate_match_confidence(
                            good_matches, inliers, inlier_ratio, len(query_kp)
                        )
                        
                        match = {
                            'card_id': candidate['card_id'],
                            'name': candidate['name'],
                            'set_code': candidate['set_code'],
                            'collector_number': candidate['collector_number'],
                            'image_uris': candidate['image_uris'],
                            'confidence': confidence,
                            'num_matches': len(good_matches),
                            'inliers': inliers,
                            'inlier_ratio': inlier_ratio,
                            'name_similarity': candidate.get('name_similarity', 0.0),
                            'match_type': 'orb_features'
                        }
                        
                        matches.append(match)
                        
                        logger.debug(f"Match: {candidate['name']} - "
                                   f"matches: {len(good_matches)}, "
                                   f"inliers: {inliers}, "
                                   f"confidence: {confidence:.3f}")
                
            except Exception as e:
                logger.warning(f"Failed to match {candidate['name']}: {e}")
                continue
        
        # Sort by confidence
        matches.sort(key=lambda x: x['confidence'], reverse=True)
        
        elapsed = time.time() - start_time
        logger.info(f"ORB feature matching completed in {elapsed:.2f}s, found {len(matches)} matches")
        
        # Save updated cache
        if len(self.features_cache) > 0:
            self.save_feature_cache()
        
        return matches[:max_matches]
    
    def identify_card(self, query_image: np.ndarray, card_name: str = None) -> Dict:
        """Main entry point for card identification using ORB features"""
        logger.info("Starting ORB-based card identification...")
        start_time = time.time()
        
        result = {
            'success': False,
            'best_match': None,
            'all_matches': [],
            'total_time': 0.0,
            'match_type': 'orb_features'
        }
        
        try:
            # If we have a card name, use it to filter candidates
            if card_name:
                logger.info(f"Using card name '{card_name}' to filter candidates")
                candidates = self.find_cards_by_name_with_features(card_name, limit=30)
                
                if not candidates:
                    logger.info("No candidates found by name")
                    result['total_time'] = time.time() - start_time
                    return result
                
                # Match against candidates
                matches = self.match_card_features(query_image, candidates, max_matches=10)
                
                if matches:
                    result['success'] = True
                    result['best_match'] = matches[0]
                    result['all_matches'] = matches
                    
                    logger.info(f"Best match: {matches[0]['name']} "
                              f"(confidence: {matches[0]['confidence']:.3f})")
            else:
                logger.info("No card name provided, cannot perform ORB matching without candidate filtering")
                # Note: Full database ORB matching would be too slow without pre-computed features
                
        except Exception as e:
            logger.error(f"ORB card identification failed: {e}")
            result['error'] = str(e)
        
        result['total_time'] = time.time() - start_time
        return result

def main():
    """Test the ORB feature matcher"""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python orb_matcher.py <card_image_path> [card_name]")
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
    matcher = ORBFeatureMatcher()
    results = matcher.identify_card(image, card_name)
    
    # Display results
    print(f"\n📊 ORB Feature Matching Results:")
    print(f"Success: {results['success']}")
    print(f"Processing Time: {results['total_time']:.2f}s")
    
    if results['best_match']:
        match = results['best_match']
        print(f"\n🏆 Best Match:")
        print(f"Name: {match['name']}")
        print(f"Set: {match['set_code']} #{match['collector_number']}")
        print(f"Confidence: {match['confidence']:.3f}")
        print(f"Feature Matches: {match['num_matches']}")
        print(f"Geometric Inliers: {match['inliers']}")
        print(f"Inlier Ratio: {match['inlier_ratio']:.3f}")
    
    if len(results['all_matches']) > 1:
        print(f"\n📋 Top Matches:")
        for i, match in enumerate(results['all_matches'][:5]):
            print(f"{i+1}. {match['name']} ({match['set_code']}) - {match['confidence']:.3f}")
    
    return 0

if __name__ == '__main__':
    exit(main())