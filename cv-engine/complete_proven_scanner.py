#!/usr/bin/env python3
"""
Complete Proven Scanner - Full pipeline using proven card detection methods
Combines proven card detection with existing matching algorithms
"""

import cv2
import numpy as np
import json
import logging
import time
from typing import List, Dict, Optional
import argparse

from proven_card_detector import ProvenCardDetector
from ocr_processor import OCRProcessor
from improved_hash_matcher import ImprovedHashMatcher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CompleteProvenScanner:
    """Complete MTG card scanning system using proven detection methods"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.proven_detector = ProvenCardDetector()
        self.ocr_processor = OCRProcessor()
        self.hash_matcher = ImprovedHashMatcher(db_path)
        
        # Configuration
        self.min_confidence_threshold = 0.3
        self.max_results = 5
        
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
                        'match_type': 'ocr_exact',
                        'confidence': 0.95
                    }
                
                return None
                
        except Exception as e:
            logger.error(f"Database lookup failed: {e}")
            return None
    
    def process_single_card(self, card_image: np.ndarray, card_index: int = 0) -> Dict:
        """Process a single detected card image"""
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
            # Step 1: OCR analysis
            logger.info("Step 1: OCR analysis...")
            ocr_results = self.ocr_processor.analyze_card_text(card_image)
            result['ocr_results'] = ocr_results
            
            # Try exact OCR match first
            if (ocr_results['success'] and 
                ocr_results['set_code'] and 
                ocr_results['collector_number']):
                
                logger.info(f"OCR found exact match: {ocr_results['set_code']} #{ocr_results['collector_number']}")
                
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
            
            # Step 2: Advanced hybrid matching
            card_name = ocr_results.get('card_name')
            logger.info(f"Step 2: Advanced hybrid matching")
            if card_name:
                logger.info(f"Using OCR card name: '{card_name}'")
            
            # Use the improved hash matcher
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
        metadata_fields = [
            'hash_confidence', 'name_similarity', 'distances', 'avg_distance', 
            'min_distance', 'distance', 'ssim_score', 'rotation', 'num_matches',
            'inliers', 'inlier_ratio'
        ]
        
        for field in metadata_fields:
            if field in match:
                standardized_match[field] = match[field]
        
        # Get additional card details from database
        card_details = self.lookup_card_by_set_info(
            match['set_code'], 
            match['collector_number']
        )
        
        if card_details:
            detail_fields = [
                'mana_cost', 'type_line', 'oracle_text', 'rarity', 
                'artist', 'colors', 'color_identity'
            ]
            for field in detail_fields:
                if field in card_details:
                    standardized_match[field] = card_details[field]
        
        return standardized_match
    
    def scan_image(self, image_path: str) -> Dict:
        """Scan an image for MTG cards using proven detection"""
        logger.info(f"Starting complete proven scan of {image_path}...")
        start_time = time.time()
        
        results = {
            'success': False,
            'image_path': image_path,
            'cards_detected': 0,
            'cards_identified': 0,
            'cards': [],
            'detection_time': 0.0,
            'total_processing_time': 0.0,
            'detection_method': 'proven'
        }
        
        try:
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                raise ValueError(f"Could not load image: {image_path}")
            
            logger.info(f"Loaded image: {image.shape[1]}x{image.shape[0]}")
            
            # Proven card detection
            logger.info("🔍 Detecting cards with proven method...")
            detection_start = time.time()
            
            candidates = self.proven_detector.detect_cards(image)
            results['cards_detected'] = len(candidates)
            results['detection_time'] = time.time() - detection_start
            
            logger.info(f"Detected {len(candidates)} card candidates using proven detection")
            
            if not candidates:
                logger.info("No cards detected in image")
                results['total_processing_time'] = time.time() - start_time
                return results
            
            # Process each detected card
            logger.info("🔤 Processing detected cards...")
            
            identified_count = 0
            
            for i, candidate in enumerate(candidates):
                logger.info(f"\\n--- Processing Card {i + 1}/{len(candidates)} ---")
                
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
            
            logger.info(f"\\n🎉 Complete proven scan complete: {identified_count}/{len(candidates)} cards identified")
            
        except Exception as e:
            logger.error(f"Image scan failed: {e}")
            results['error'] = str(e)
        
        results['total_processing_time'] = time.time() - start_time
        return results
    
    def create_debug_visualization(self, image_path: str, results: Dict) -> str:
        """Create comprehensive debug visualization"""
        try:
            image = cv2.imread(image_path)
            if image is None:
                return None
            
            # Create visualization with detection method info
            vis_image = image.copy()
            
            # Add header with detection info
            cv2.putText(vis_image, f"Complete Proven Scanner", 
                       (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.putText(vis_image, f"Cards: {results['cards_detected']} detected, {results['cards_identified']} identified", 
                       (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            
            # Add results for each card
            y_pos = 90
            for i, card_result in enumerate(results['cards']):
                if card_result['success'] and card_result['best_match']:
                    match = card_result['best_match']
                    text = f"Card {i+1}: {match['name']} ({match['confidence']:.2f})"
                    cv2.putText(vis_image, text, (10, y_pos), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                    y_pos += 25
                else:
                    text = f"Card {i+1}: No identification"
                    cv2.putText(vis_image, text, (10, y_pos), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
                    y_pos += 25
            
            # Save visualization
            output_path = image_path.replace('.', '_complete_proven_results.')
            cv2.imwrite(output_path, vis_image)
            return output_path
            
        except Exception as e:
            logger.error(f"Failed to create debug visualization: {e}")
            return None

def main():
    """Main entry point for complete proven card scanner"""
    parser = argparse.ArgumentParser(description='Complete Proven MTG Card Scanner')
    parser.add_argument('image_path', help='Path to image file')
    parser.add_argument('--db-path', default='../database/mtg_cards.db', 
                       help='Path to SQLite database')
    parser.add_argument('--output', '-o', help='Output JSON file path')
    parser.add_argument('--debug', '-d', action='store_true',
                       help='Create debug visualization')
    parser.add_argument('--verbose', action='store_true',
                       help='Enable verbose logging')
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    print("🃏 Complete Proven MTG Card Scanner")
    print("=" * 60)
    
    # Initialize scanner
    scanner = CompleteProvenScanner(args.db_path)
    
    # Scan image
    results = scanner.scan_image(args.image_path)
    
    # Display results
    print(f"\\n📊 Scan Results:")
    print(f"Image: {results['image_path']}")
    print(f"Detection Method: {results['detection_method']}")
    print(f"Cards Detected: {results['cards_detected']}")
    print(f"Cards Identified: {results['cards_identified']}")
    print(f"Success: {results['success']}")
    print(f"Detection Time: {results['detection_time']:.2f}s")
    print(f"Total Time: {results['total_processing_time']:.2f}s")
    
    for i, card in enumerate(results['cards']):
        print(f"\\n🎴 Card {i + 1}:")
        print(f"  Detected: ✅ (confidence: {card['detection_confidence']:.2f})")
        print(f"  Area: {card['card_area_fraction']:.1%} of image")
        
        if card['success'] and card['best_match']:
            match = card['best_match']
            print(f"  Identified: ✅ {match['name']}")
            print(f"  Set: {match['set_code']} #{match['collector_number']}")
            print(f"  Match Method: {match['match_type']}")
            print(f"  Confidence: {match['confidence']:.3f}")
            
            # Show method-specific details
            if 'num_matches' in match:
                print(f"  ORB Features: {match['num_matches']} matches, "
                      f"{match.get('inliers', 0)} inliers")
            elif 'hash_confidence' in match:
                print(f"  Hash Details: confidence={match['hash_confidence']:.3f}")
            elif 'distance' in match:
                print(f"  Statistical: distance={match['distance']:.1f}")
            
            if 'ocr_results' in card and card['ocr_results']['success']:
                ocr = card['ocr_results']
                print(f"  OCR Success: Set={ocr.get('set_code', 'None')}, "
                      f"Name='{ocr.get('card_name', 'None')}'")
        else:
            print(f"  Identified: ❌")
            if 'error' in card:
                print(f"  Error: {card['error']}")
    
    # Save JSON output
    if args.output:
        with open(args.output, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\\n💾 Results saved to: {args.output}")
    
    # Create debug visualization
    if args.debug:
        viz_path = scanner.create_debug_visualization(args.image_path, results)
        if viz_path:
            print(f"🖼️ Debug visualization saved to: {viz_path}")
    
    # Provide recommendations if no cards detected
    if results['cards_detected'] == 0:
        print(f"\\n💡 No cards detected. Try:")
        print(f"   • Ensure good lighting without shadows")
        print(f"   • Card should be clearly visible and unobstructed")
        print(f"   • Use contrasting background")
        print(f"   • Make sure card occupies significant portion of image")
        print(f"   • Avoid reflections on card surface")
        print(f"   • Try taking photo from directly above the card")
    
    return 0 if results['success'] else 1

if __name__ == '__main__':
    exit(main())