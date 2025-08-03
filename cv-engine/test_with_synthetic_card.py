#!/usr/bin/env python3
"""
Test card detection with a synthetic card image to verify the pipeline works
This helps isolate whether the issue is with card detection or matching
"""

import cv2
import numpy as np
import json
import logging
from card_scanner import MTGCardScanner
from improved_hash_matcher import ImprovedHashMatcher

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def create_synthetic_card():
    """Create a synthetic MTG card image for testing"""
    # Standard MTG card proportions: 63mm x 88mm ≈ 5:7 ratio
    card_width = 300
    card_height = 420
    
    # Create card background
    card = np.ones((card_height, card_width, 3), dtype=np.uint8) * 240  # Light gray background
    
    # Add card border (black)
    cv2.rectangle(card, (5, 5), (card_width-5, card_height-5), (0, 0, 0), 3)
    
    # Add name area (top)
    cv2.rectangle(card, (15, 15), (card_width-15, 60), (220, 220, 220), -1)
    cv2.putText(card, "Lightning Bolt", (25, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    
    # Add mana cost (top right)
    cv2.circle(card, (card_width-30, 35), 15, (255, 100, 100), -1)
    cv2.putText(card, "R", (card_width-35, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    
    # Add art area (middle)
    art_color = (150, 100, 200)  # Purple-ish for lightning
    cv2.rectangle(card, (15, 70), (card_width-15, 250), art_color, -1)
    
    # Add some "lightning" patterns in art
    for i in range(5):
        x1 = 50 + i * 40
        y1 = 100 + np.random.randint(-20, 20)
        x2 = x1 + np.random.randint(-30, 30)
        y2 = y1 + 100 + np.random.randint(-20, 20)
        cv2.line(card, (x1, y1), (x2, y2), (255, 255, 100), 3)
    
    # Add type line
    cv2.rectangle(card, (15, 260), (card_width-15, 285), (200, 200, 200), -1)
    cv2.putText(card, "Instant", (25, 278), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    
    # Add text box
    cv2.rectangle(card, (15, 295), (card_width-15, 370), (250, 250, 250), -1)
    cv2.putText(card, "Lightning Bolt deals 3", (25, 315), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    cv2.putText(card, "damage to any target.", (25, 335), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    
    # Add set info (bottom left)
    cv2.putText(card, "M21", (20, card_height-20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    cv2.putText(card, "148", (55, card_height-20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    
    return card

def create_card_on_table():
    """Create a realistic scene with a card on a table"""
    # Create table background
    table_width = 800
    table_height = 600
    table = np.ones((table_height, table_width, 3), dtype=np.uint8) * 180  # Gray table
    
    # Add some table texture
    noise = np.random.randint(-20, 20, (table_height, table_width, 3))
    table = np.clip(table.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    
    # Create synthetic card
    card = create_synthetic_card()
    card_height, card_width = card.shape[:2]
    
    # Place card on table (slightly rotated for realism)
    angle = 5  # degrees
    center_x = table_width // 2
    center_y = table_height // 2
    
    # Rotation matrix
    M = cv2.getRotationMatrix2D((card_width//2, card_height//2), angle, 1.0)
    rotated_card = cv2.warpAffine(card, M, (card_width, card_height), borderValue=(180, 180, 180))
    
    # Place on table
    start_x = center_x - card_width // 2
    start_y = center_y - card_height // 2
    end_x = start_x + card_width
    end_y = start_y + card_height
    
    # Ensure we don't go out of bounds
    start_x = max(0, start_x)
    start_y = max(0, start_y)
    end_x = min(table_width, end_x)
    end_y = min(table_height, end_y)
    
    # Adjust card size if needed
    card_fit_width = end_x - start_x
    card_fit_height = end_y - start_y
    
    if card_fit_width != card_width or card_fit_height != card_height:
        rotated_card = cv2.resize(rotated_card, (card_fit_width, card_fit_height))
    
    # Blend card onto table
    table[start_y:end_y, start_x:end_x] = rotated_card
    
    return table

def test_synthetic_pipeline():
    """Test the entire pipeline with synthetic card"""
    print("🧪 TESTING WITH SYNTHETIC CARD")
    print("=" * 50)
    
    # Create synthetic card scene
    print("📷 Creating synthetic card scene...")
    scene = create_card_on_table()
    
    # Save for inspection
    cv2.imwrite("synthetic_card_scene.jpg", scene)
    print(f"   Saved scene to: synthetic_card_scene.jpg")
    
    # Test card scanner
    print(f"\n🔍 Testing Card Scanner Pipeline:")
    scanner = MTGCardScanner()
    
    # Save synthetic scene and test
    temp_path = "temp_synthetic_scene.jpg"
    cv2.imwrite(temp_path, scene)
    
    results = scanner.scan_image(temp_path)
    
    print(f"   Cards detected: {results['cards_detected']}")
    print(f"   Cards identified: {results['cards_identified']}")
    print(f"   Success: {results['success']}")
    print(f"   Total time: {results['total_processing_time']:.2f}s")
    
    if results['cards']:
        for i, card_result in enumerate(results['cards']):
            print(f"\n   Card {i+1}:")
            print(f"     Detection confidence: {card_result.get('detection_confidence', 0):.3f}")
            print(f"     Processing success: {card_result['success']}")
            
            if card_result['success'] and card_result['best_match']:
                match = card_result['best_match']
                print(f"     Match: {match['name']}")
                print(f"     Set: {match['set_code']} #{match['collector_number']}")
                print(f"     Confidence: {match['confidence']:.3f}")
                print(f"     Method: {match['match_type']}")
            
            if 'ocr_results' in card_result:
                ocr = card_result['ocr_results']
                print(f"     OCR success: {ocr['success']}")
                if ocr.get('card_name'):
                    print(f"     OCR card name: '{ocr['card_name']}'")
    
    return results

def test_database_connection():
    """Test direct database connection and queries"""
    print(f"\n🗄️ TESTING DATABASE CONNECTION")
    print("=" * 50)
    
    try:
        import sqlite3
        db_path = '../database/mtg_cards.db'
        
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            
            # Test Lightning Bolt queries
            print(f"🔍 Lightning Bolt database test:")
            
            cursor.execute("SELECT COUNT(*) FROM cards WHERE name = 'Lightning Bolt'")
            count = cursor.fetchone()[0]
            print(f"   Total Lightning Bolt cards: {count}")
            
            cursor.execute('''
                SELECT c.name, c.set_code, c.collector_number, vf.phash
                FROM cards c
                JOIN visual_features vf ON c.id = vf.card_id
                WHERE c.name = 'Lightning Bolt'
                LIMIT 3
            ''')
            
            print(f"   Sample cards with hashes:")
            for row in cursor.fetchall():
                name, set_code, collector_num, phash = row
                print(f"     {name} ({set_code} #{collector_num}) - Hash: {phash[:16]}...")
            
            # Test improved matcher name search
            print(f"\n🔍 Testing name search:")
            matcher = ImprovedHashMatcher()
            candidates = matcher.find_cards_by_name("Lightning Bolt", limit=3)
            print(f"   Found {len(candidates)} candidates")
            
            for candidate in candidates:
                print(f"     {candidate['name']} ({candidate['set_code']}) - Similarity: {candidate['name_similarity']:.3f}")
        
        return True
        
    except Exception as e:
        print(f"❌ Database test failed: {e}")
        return False

def main():
    print("🧪 MTG CARD SCANNER - SYNTHETIC TEST")
    print("=" * 60)
    
    # Test database first
    if not test_database_connection():
        return 1
    
    # Test with synthetic card
    results = test_synthetic_pipeline()
    
    print(f"\n🎯 SYNTHETIC TEST SUMMARY")
    print("=" * 50)
    
    if results['success']:
        print(f"✅ Synthetic test PASSED")
        print(f"   Detection and identification working correctly")
        print(f"   Issue likely with real card images (quality, lighting, etc.)")
        
        print(f"\n💡 For real card images, try:")
        print(f"   • Ensure good lighting (no shadows)")
        print(f"   • Card should be clearly visible and unobstructed")
        print(f"   • Background should be contrasting (not similar color to card)")
        print(f"   • Card should occupy significant portion of image")
        print(f"   • Avoid reflections on card surface")
        
    else:
        print(f"❌ Synthetic test FAILED")
        print(f"   Issue is with the detection/identification pipeline")
        print(f"   Check the logs above for specific errors")
    
    print(f"\n📁 Files created:")
    print(f"   • synthetic_card_scene.jpg - Test scene")
    print(f"   • temp_synthetic_scene.jpg - Temporary file")
    
    return 0 if results['success'] else 1

if __name__ == '__main__':
    exit(main())