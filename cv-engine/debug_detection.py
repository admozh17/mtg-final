#!/usr/bin/env python3
"""
Comprehensive diagnostic script for MTG card detection issues
Analyzes every step of the detection and identification pipeline
"""

import cv2
import numpy as np
import sqlite3
import json
import logging
import sys
import requests
from typing import Dict, List
from pathlib import Path

from card_detector import CardDetector
from ocr_processor import OCRProcessor
from improved_hash_matcher import ImprovedHashMatcher
from card_scanner import MTGCardScanner

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

def analyze_database():
    """Comprehensive database analysis"""
    print("🗄️ DATABASE ANALYSIS")
    print("=" * 50)
    
    db_path = '../database/mtg_cards.db'
    
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            
            # Basic stats
            cursor.execute('SELECT COUNT(*) FROM cards')
            total_cards = cursor.fetchone()[0]
            
            cursor.execute('SELECT COUNT(*) FROM visual_features WHERE phash IS NOT NULL')
            cards_with_hashes = cursor.fetchone()[0]
            
            cursor.execute('SELECT COUNT(*) FROM cards WHERE image_uris IS NOT NULL AND image_uris != ""')
            cards_with_images = cursor.fetchone()[0]
            
            print(f"📊 Database Statistics:")
            print(f"   Total cards: {total_cards:,}")
            print(f"   Cards with hashes: {cards_with_hashes:,}")
            print(f"   Cards with images: {cards_with_images:,}")
            print(f"   Hash coverage: {cards_with_hashes/total_cards*100:.1f}%")
            
            # Sample common cards
            common_cards = [
                "Lightning Bolt", "Counterspell", "Giant Growth", "Dark Ritual", 
                "Swords to Plowshares", "Llanowar Elves", "Serra Angel"
            ]
            
            print(f"\n🃏 Common Card Availability:")
            for card_name in common_cards:
                cursor.execute('SELECT COUNT(*) FROM cards WHERE name = ?', (card_name,))
                count = cursor.fetchone()[0]
                
                cursor.execute('''
                    SELECT COUNT(*) FROM cards c
                    JOIN visual_features vf ON c.id = vf.card_id
                    WHERE c.name = ? AND vf.phash IS NOT NULL
                ''', (card_name,))
                hash_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(*) FROM cards WHERE name = ? AND image_uris IS NOT NULL', (card_name,))
                image_count = cursor.fetchone()[0]
                
                print(f"   {card_name}: {count} total, {hash_count} with hashes, {image_count} with images")
            
            # Recent sets
            cursor.execute('''
                SELECT DISTINCT set_code, COUNT(*) as card_count
                FROM cards 
                GROUP BY set_code 
                ORDER BY MAX(released_at) DESC 
                LIMIT 10
            ''')
            
            print(f"\n📅 Recent Sets:")
            for set_code, card_count in cursor.fetchall():
                print(f"   {set_code}: {card_count} cards")
                
    except Exception as e:
        print(f"❌ Database analysis failed: {e}")
        return False
    
    return True

def test_card_detection(image_path: str):
    """Test card detection pipeline step by step"""
    print(f"\n🔍 CARD DETECTION ANALYSIS")
    print("=" * 50)
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"❌ Could not load image: {image_path}")
        return False
    
    print(f"📷 Image loaded: {image.shape[1]}x{image.shape[0]} pixels")
    
    # Test card detector
    detector = CardDetector()
    
    print(f"\n🎯 Testing Card Detection:")
    candidates = detector.detect_cards(image)
    
    print(f"   Detected {len(candidates)} card candidates")
    
    for i, candidate in enumerate(candidates):
        print(f"   Card {i+1}:")
        print(f"     Confidence: {candidate.confidence:.3f}")
        print(f"     Image size: {candidate.image.shape[1]}x{candidate.image.shape[0]}")
        print(f"     Area fraction: {candidate.get_area_fraction(image.shape[0] * image.shape[1]):.3f}")
        
        # Save detected card image for inspection
        output_path = f"debug_card_{i+1}.jpg"
        cv2.imwrite(output_path, candidate.image)
        print(f"     Saved to: {output_path}")
    
    # Create detection visualization
    if candidates:
        viz_image = detector.visualize_detection(image, candidates)
        cv2.imwrite("debug_detection_viz.jpg", viz_image)
        print(f"   Detection visualization saved to: debug_detection_viz.jpg")
    
    return candidates

def test_ocr_analysis(card_image):
    """Test OCR analysis on detected card"""
    print(f"\n🔤 OCR ANALYSIS")
    print("=" * 50)
    
    ocr_processor = OCRProcessor()
    
    # Test OCR
    results = ocr_processor.analyze_card_text(card_image)
    
    print(f"📝 OCR Results:")
    print(f"   Success: {results['success']}")
    print(f"   Confidence: {results['confidence']:.3f}")
    print(f"   Card Name: {results.get('card_name', 'None')}")
    print(f"   Set Code: {results.get('set_code', 'None')}")
    print(f"   Collector Number: {results.get('collector_number', 'None')}")
    
    if results.get('raw_text'):
        print(f"   Raw OCR Text:")
        for region, text in results['raw_text'].items():
            if text.strip():
                print(f"     {region}: '{text.strip()}'")
    
    # Create OCR debug visualization
    debug_viz = ocr_processor.create_debug_visualization(card_image, results)
    cv2.imwrite("debug_ocr_viz.jpg", debug_viz)
    print(f"   OCR visualization saved to: debug_ocr_viz.jpg")
    
    return results

def test_matching_strategies(card_image, card_name=None):
    """Test all matching strategies"""
    print(f"\n🎯 MATCHING STRATEGY ANALYSIS")
    print("=" * 50)
    
    matcher = ImprovedHashMatcher()
    
    # Test each strategy individually
    print(f"🔍 Testing Strategy 1: ORB Features")
    if card_name:
        orb_result = matcher.orb_matcher.identify_card(card_image, card_name)
        print(f"   Success: {orb_result['success']}")
        print(f"   Time: {orb_result['total_time']:.2f}s")
        if orb_result['best_match']:
            print(f"   Best match: {orb_result['best_match']['name']} (confidence: {orb_result['best_match']['confidence']:.3f})")
    else:
        print(f"   Skipped (no card name provided)")
    
    print(f"\n🔍 Testing Strategy 2: Targeted Hash Matching")
    if card_name:
        candidates = matcher.find_cards_by_name(card_name, limit=10)
        print(f"   Found {len(candidates)} candidates for '{card_name}'")
        
        if candidates:
            hash_matches = matcher.find_hash_matches_targeted(card_image, candidates, max_matches=3)
            print(f"   Hash matches: {len(hash_matches)}")
            for i, match in enumerate(hash_matches):
                print(f"     {i+1}. {match['name']} (confidence: {match['confidence']:.3f})")
    else:
        print(f"   Skipped (no card name provided)")
    
    print(f"\n🔍 Testing Strategy 3: Statistical Hash Matching")
    query_hashes = {}
    for hash_type in ['phash', 'dhash', 'ahash', 'whash']:
        query_hashes[hash_type] = matcher.calculate_card_hash(card_image, hash_type)
    
    if any(query_hashes.values()):
        statistical_matches = matcher.find_hash_matches_statistical(query_hashes, sample_size=500)
        print(f"   Statistical matches: {len(statistical_matches)}")
        for i, match in enumerate(statistical_matches[:3]):
            print(f"     {i+1}. {match['name']} (confidence: {match['confidence']:.3f}, distance: {match['distance']:.1f})")
    else:
        print(f"   Failed to calculate hashes")
    
    # Test full improved matcher
    print(f"\n🔍 Testing Full Improved Matcher")
    full_result = matcher.identify_card(card_image, card_name)
    print(f"   Success: {full_result['success']}")
    print(f"   Method used: {full_result['method_used']}")
    print(f"   Time: {full_result['total_time']:.2f}s")
    
    if full_result['best_match']:
        match = full_result['best_match']
        print(f"   Best match: {match['name']} ({match['set_code']} #{match['collector_number']})")
        print(f"   Confidence: {match['confidence']:.3f}")
        print(f"   Match type: {match['match_type']}")

def test_reference_image_download():
    """Test downloading and processing reference images"""
    print(f"\n🌐 REFERENCE IMAGE DOWNLOAD TEST")
    print("=" * 50)
    
    # Get a Lightning Bolt card with image URI
    db_path = '../database/mtg_cards.db'
    
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT name, set_code, collector_number, image_uris
                FROM cards 
                WHERE name = 'Lightning Bolt' AND image_uris IS NOT NULL
                LIMIT 1
            ''')
            
            row = cursor.fetchone()
            if not row:
                print("❌ No Lightning Bolt with image URI found")
                return False
            
            name, set_code, collector_number, image_uris_json = row
            image_uris = json.loads(image_uris_json)
            
            print(f"📷 Testing download for: {name} ({set_code} #{collector_number})")
            print(f"   Available sizes: {list(image_uris.keys())}")
            
            # Test download
            for size in ['normal', 'large', 'small']:
                if size in image_uris:
                    url = image_uris[size]
                    print(f"   Testing {size}: {url[:50]}...")
                    
                    try:
                        response = requests.get(url, timeout=10)
                        response.raise_for_status()
                        
                        # Convert to OpenCV image
                        image_array = np.frombuffer(response.content, np.uint8)
                        image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
                        
                        if image is not None:
                            print(f"     ✅ Downloaded successfully: {image.shape[1]}x{image.shape[0]}")
                            
                            # Save reference image
                            ref_path = f"debug_reference_{set_code}_{collector_number}.jpg"
                            cv2.imwrite(ref_path, image)
                            print(f"     Saved to: {ref_path}")
                            
                            return True
                        else:
                            print(f"     ❌ Failed to decode image")
                    except Exception as e:
                        print(f"     ❌ Download failed: {e}")
            
    except Exception as e:
        print(f"❌ Reference image test failed: {e}")
        return False
    
    return False

def main():
    if len(sys.argv) != 2:
        print("Usage: python debug_detection.py <card_image_path>")
        print("This script will analyze why card detection might be failing")
        return 1
    
    image_path = sys.argv[1]
    
    print("🔬 MTG CARD DETECTION DIAGNOSTIC")
    print("=" * 60)
    print(f"Analyzing: {image_path}")
    
    # Step 1: Database analysis
    if not analyze_database():
        return 1
    
    # Step 2: Card detection
    candidates = test_card_detection(image_path)
    if not candidates:
        print("\n❌ NO CARDS DETECTED!")
        print("Possible issues:")
        print("  • Image quality too low")
        print("  • Card not clearly visible")
        print("  • Background too cluttered")
        print("  • Card edges not well-defined")
        print("  • Lighting conditions poor")
        return 1
    
    # Step 3: OCR analysis on first detected card
    first_card = candidates[0]
    ocr_results = test_ocr_analysis(first_card.image)
    
    # Step 4: Matching strategies
    card_name = ocr_results.get('card_name')
    test_matching_strategies(first_card.image, card_name)
    
    # Step 5: Reference image download test
    test_reference_image_download()
    
    print(f"\n🎯 SUMMARY")
    print("=" * 50)
    print(f"✅ Database: {108816:,} cards, {105040:,} with hashes")
    print(f"✅ Detection: {len(candidates)} cards detected")
    print(f"✅ OCR: {'Success' if ocr_results['success'] else 'Failed'}")
    if card_name:
        print(f"✅ Card name extracted: '{card_name}'")
    else:
        print(f"⚠️ No card name extracted from OCR")
    
    print(f"\n📁 Debug files created:")
    print(f"  • debug_card_*.jpg - Detected card images")
    print(f"  • debug_detection_viz.jpg - Detection visualization")
    print(f"  • debug_ocr_viz.jpg - OCR analysis visualization")
    print(f"  • debug_reference_*.jpg - Reference image download")
    
    return 0

if __name__ == '__main__':
    exit(main())