#!/usr/bin/env python3
"""
Complete MTG Card Scanner - Combines detection, OCR, and hash matching
Main entry point for the computer vision engine
"""

import cv2
import numpy as np
import json
import logging
import time
from typing import List, Dict, Optional
import argparse

from card_detector import CardDetector, CardCandidate
from proven_card_detector import ProvenCardDetector
from ocr_processor import OCRProcessor
from improved_ocr_processor import ImprovedOCRProcessor
from improved_hash_matcher import ImprovedHashMatcher

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MTGCardScanner:
    """Complete MTG card scanning system"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.detector = CardDetector()
        self.proven_detector = ProvenCardDetector()  # New proven detector
        self.ocr_processor = OCRProcessor()
        self.improved_ocr_processor = ImprovedOCRProcessor(db_path)  # New improved OCR
        self.hash_matcher = ImprovedHashMatcher(db_path)
        
        # Configuration
        self.min_confidence_threshold = 0.4
        self.max_results = 5
        self.fast_mode = True  # Enable fast mode for production
        self.use_proven_detector = True  # Use proven detector by default
        self.use_improved_ocr = True  # Use improved OCR by default
        
    def lookup_card_by_set_info(self, set_code: str, collector_number: str) -> Optional[Dict]:
        """Look up card in database by set code and collector number"""
        import sqlite3
        
        try:
            with sqlite3.connect(self.hash_matcher.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT id, name, set_code, collector_number, mana_cost, type_line,
                           oracle_text, rarity, artist, image_uris, colors, color_identity
                    FROM cards 
                    WHERE UPPER(set_code) = UPPER(?) AND collector_number = ?
                    LIMIT 1
                ''', (set_code, collector_number))
                
                row = cursor.fetchone()
                
                if row:
                    card_id, name, set_code, collector_number, mana_cost, type_line, oracle_text, rarity, artist, image_uris, colors, color_identity = row
                    
                    return {
                        'card_id': card_id,
                        'name': name,
                        'set_code': set_code,
                        'collector_number': collector_number,
                        'mana_cost': mana_cost or '',
                        'type_line': type_line or '',
                        'oracle_text': oracle_text or '',
                        'rarity': rarity or '',
                        'artist': artist or '',
                        'image_uris': json.loads(image_uris) if image_uris else {},
                        'colors': json.loads(colors) if colors else [],
                        'color_identity': json.loads(color_identity) if color_identity else [],
                        'match_type': 'ocr',
                        'confidence': 0.95  # High confidence for exact OCR match
                    }
                
                return None
                
        except Exception as e:
            logger.error(f"Database lookup failed: {e}")
            return None
    
    def process_single_card(self, card_image: np.ndarray, card_index: int = 0) -> Dict:
        """Process a single detected card image using hybrid OCR + hash matching"""
        logger.info(f"Processing card {card_index + 1}...")
        start_time = time.time()
        
        result = {
            'success': False,
            'card_index': card_index,
            'matches': [],
            'best_match': None,
            'ocr_results': {},
            'hash_results': {},
            'processing_time': 0.0,
            'match_type': 'none'
        }
        
        try:
            # Step 1: OCR analysis to extract card name and set info
            logger.info("Step 1: OCR analysis...")
            if self.use_improved_ocr:
                logger.info("Using improved OCR processor...")
                ocr_results = self.improved_ocr_processor.analyze_card_text(card_image)
            else:
                logger.info("Using standard OCR processor...")
                ocr_results = self.ocr_processor.analyze_card_text(card_image)
            result['ocr_results'] = ocr_results
            
            # Try exact OCR match first (set code + collector number)
            if (ocr_results['success'] and 
                ocr_results['set_code'] and 
                ocr_results['collector_number']):
                
                logger.info(f"OCR found exact match: {ocr_results['set_code']} #{ocr_results['collector_number']}")
                
                # Look up card by set info
                card_data = self.lookup_card_by_set_info(
                    ocr_results['set_code'], 
                    ocr_results['collector_number']
                )
                
                if card_data:
                    result['success'] = True
                    result['best_match'] = card_data
                    result['match_type'] = 'ocr_exact'
                    result['matches'] = [card_data]
                    
                    logger.info(f"✅ OCR exact identification successful: {card_data['name']}")
                    result['processing_time'] = time.time() - start_time
                    return result
                else:
                    logger.info("OCR info found but no database match")
            
            # Step 2: Advanced hybrid matching using improved matcher
            card_name = ocr_results.get('card_name')
            logger.info(f"Step 2: Advanced hybrid matching")
            if card_name:
                logger.info(f"Using OCR card name: '{card_name}'")
            
            # Use the improved hash matcher which combines ORB features, targeted hashing, and statistical fallback
            hash_results = self.hash_matcher.identify_card(card_image, card_name, use_ssim=False)
            result['hash_results'] = hash_results
            
            if hash_results['success'] and hash_results['best_match']:
                best_match = hash_results['best_match']
                
                # Standardize the match format
                standardized_match = self.standardize_match_format(best_match)
                
                result['success'] = True
                result['best_match'] = standardized_match
                result['match_type'] = hash_results['method_used']
                result['matches'] = [self.standardize_match_format(m) for m in hash_results['all_matches'][:5]]
                
                logger.info(f"✅ Advanced matching successful: {standardized_match['name']} "
                          f"(method: {hash_results['method_used']}, confidence: {standardized_match['confidence']:.3f})")
            else:
                logger.info("Advanced matching did not find confident matches")
            
        except Exception as e:
            logger.error(f"Card processing failed: {e}")
            result['error'] = str(e)
        
        result['processing_time'] = time.time() - start_time
        return result
    
    def standardize_match_format(self, match: Dict) -> Dict:
        """Standardize match format from different matching methods"""
        standardized_match = {
            'card_id': match['card_id'],
            'name': match['name'],
            'set_code': match['set_code'],
            'collector_number': match['collector_number'],
            'image_uris': match['image_uris'],
            'match_type': match['match_type'],
            'confidence': match['confidence']
        }
        
        # Add method-specific metadata
        if 'hash_confidence' in match:
            standardized_match['hash_confidence'] = match['hash_confidence']
        if 'name_similarity' in match:
            standardized_match['name_similarity'] = match['name_similarity']
        if 'distances' in match:
            standardized_match['hash_distances'] = match['distances']
        if 'avg_distance' in match:
            standardized_match['avg_distance'] = match['avg_distance']
        if 'min_distance' in match:
            standardized_match['min_distance'] = match['min_distance']
        if 'distance' in match:
            standardized_match['distance'] = match['distance']
        if 'ssim_score' in match:
            standardized_match['ssim_score'] = match['ssim_score']
        if 'rotation' in match:
            standardized_match['rotation'] = match['rotation']
        
        # ORB feature-specific metadata
        if 'num_matches' in match:
            standardized_match['num_matches'] = match['num_matches']
        if 'inliers' in match:
            standardized_match['inliers'] = match['inliers']
        if 'inlier_ratio' in match:
            standardized_match['inlier_ratio'] = match['inlier_ratio']
        
        # Get additional card details from database
        card_details = self.lookup_card_by_set_info(
            match['set_code'], 
            match['collector_number']
        )
        
        if card_details:
            standardized_match.update({
                'mana_cost': card_details['mana_cost'],
                'type_line': card_details['type_line'],
                'oracle_text': card_details['oracle_text'],
                'rarity': card_details['rarity'],
                'artist': card_details['artist'],
                'colors': card_details['colors'],
                'color_identity': card_details['color_identity']
            })
        
        return standardized_match
    
    def scan_image(self, image_path: str) -> Dict:
        """Scan an image for MTG cards"""
        logger.info(f"Starting scan of {image_path}...")
        start_time = time.time()
        
        results = {
            'success': False,
            'image_path': image_path,
            'cards_detected': 0,
            'cards_identified': 0,
            'cards': [],
            'detection_time': 0.0,
            'total_processing_time': 0.0,
            'detection_method': 'unknown'
        }
        
        try:
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                raise ValueError(f"Could not load image: {image_path}")
            
            logger.info(f"Loaded image: {image.shape[1]}x{image.shape[0]}")
            
            # Step 1: Detect card candidates
            logger.info("🔍 Detecting cards...")
            detection_start = time.time()
            
            if self.use_proven_detector:
                logger.info("Using proven card detection method...")
                candidates = self.proven_detector.detect_cards(image)
                results['detection_method'] = 'proven'
            else:
                logger.info("Using standard card detection method...")
                candidates = self.detector.detect_cards(image)
                results['detection_method'] = 'standard'
                
            results['cards_detected'] = len(candidates)
            results['detection_time'] = time.time() - detection_start
            
            logger.info(f"Detected {len(candidates)} card candidates using {results['detection_method']} detection")
            
            if not candidates:
                logger.info("No cards detected in image")
                results['total_processing_time'] = time.time() - start_time
                return results
            
            # Step 2: Process each detected card
            logger.info("🔤 Processing detected cards...")
            
            identified_count = 0
            
            for i, candidate in enumerate(candidates):
                logger.info(f"\n--- Processing Card {i + 1}/{len(candidates)} ---")
                
                card_result = self.process_single_card(candidate.image, i)
                card_result['detection_confidence'] = candidate.confidence
                card_result['card_area_fraction'] = candidate.get_area_fraction(
                    image.shape[0] * image.shape[1]
                )
                
                results['cards'].append(card_result)
                
                if card_result['success']:
                    identified_count += 1
            
            results['cards_identified'] = identified_count
            results['success'] = identified_count > 0
            
            logger.info(f"\n🎉 Scan complete: {identified_count}/{len(candidates)} cards identified")
            
        except Exception as e:
            logger.error(f"Image scan failed: {e}")
            results['error'] = str(e)
        
        results['total_processing_time'] = time.time() - start_time
        return results
    
    def create_results_visualization(self, image_path: str, scan_results: Dict) -> str:
        """Create visualization of scan results"""
        try:
            image = cv2.imread(image_path)
            if image is None:
                return None
            
            # Draw results on image
            for card_result in scan_results['cards']:
                if card_result['success'] and card_result['best_match']:
                    match = card_result['best_match']
                    
                    # This would need polygon coordinates from detection
                    # For now, just add text overlay
                    text = f"{match['name']} ({match['confidence']:.2f})"
                    cv2.putText(image, text, (50, 50 + card_result['card_index'] * 30),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            # Save visualization
            output_path = image_path.replace('.', '_results.')
            cv2.imwrite(output_path, image)
            return output_path
            
        except Exception as e:
            logger.error(f"Failed to create visualization: {e}")
            return None

def main():
    """Main entry point for command line usage"""
    parser = argparse.ArgumentParser(description='MTG Card Scanner')
    parser.add_argument('image_path', help='Path to image file')
    parser.add_argument('--db-path', default='../database/mtg_cards.db', 
                       help='Path to SQLite database')
    parser.add_argument('--output', '-o', help='Output JSON file path')
    parser.add_argument('--visualize', '-v', action='store_true',
                       help='Create visualization image')
    parser.add_argument('--verbose', action='store_true',
                       help='Enable verbose logging')
    parser.add_argument('--detector', choices=['standard', 'proven'], default='proven',
                       help='Card detection method to use (default: proven)')
    parser.add_argument('--ocr', choices=['standard', 'improved'], default='improved',
                       help='OCR processor to use (default: improved)')
    parser.add_argument('--json', action='store_true',
                       help='Output results in JSON format for API integration')
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    elif args.json:
        # Suppress all logging in JSON mode for clean output
        logging.getLogger().setLevel(logging.CRITICAL)
    
    if not args.json:
        print("🃏 MTG Card Scanner")
        print("=" * 50)
    
    # Initialize scanner
    scanner = MTGCardScanner(args.db_path)
    scanner.use_proven_detector = (args.detector == 'proven')
    scanner.use_improved_ocr = (args.ocr == 'improved')
    
    # Scan image
    results = scanner.scan_image(args.image_path)
    
    # Output results
    if args.json:
        # JSON output for API integration
        print(json.dumps(results, indent=2, default=str))
    else:
        # Human-readable output
        print(f"\n📊 Scan Results:")
        print(f"Image: {results['image_path']}")
        print(f"Detection Method: {results['detection_method']}")  
        print(f"Cards Detected: {results['cards_detected']}")
        print(f"Cards Identified: {results['cards_identified']}")
        print(f"Success: {results['success']}")
        print(f"Detection Time: {results['detection_time']:.2f}s")
        print(f"Total Time: {results['total_processing_time']:.2f}s")
        
        for i, card in enumerate(results['cards']):
            print(f"\n🎴 Card {i + 1}:")
            print(f"  Detected: ✅ (confidence: {card['detection_confidence']:.2f})")
            
            if card['success'] and card['best_match']:
                match = card['best_match']
                print(f"  Identified: ✅ {match['name']}")
                print(f"  Set: {match['set_code']} #{match['collector_number']}")
                print(f"  Match Type: {match['match_type']}")
                print(f"  Confidence: {match['confidence']:.3f}")
                
                if 'ocr_results' in card and card['ocr_results']['success']:
                    ocr = card['ocr_results']
                    print(f"  OCR: {ocr['set_code']} #{ocr['collector_number']} "
                          f"(confidence: {ocr['confidence']:.2f})")
            else:
                print(f"  Identified: ❌")
                if 'error' in card:
                    print(f"  Error: {card['error']}")
    
    # Save JSON output
    if args.output:
        with open(args.output, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        if not args.json:
            print(f"\n💾 Results saved to: {args.output}")
    
    # Create visualization
    if args.visualize:
        viz_path = scanner.create_results_visualization(args.image_path, results)
        if viz_path and not args.json:
            print(f"🖼️ Visualization saved to: {viz_path}")
    
    return 0 if results['success'] else 1

if __name__ == '__main__':
    exit(main())