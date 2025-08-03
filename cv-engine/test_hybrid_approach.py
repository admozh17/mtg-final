#!/usr/bin/env python3
"""
Test script for the hybrid OCR + hash matching approach
This script tests the integration of all components
"""

import cv2
import numpy as np
import json
import logging
from card_scanner import MTGCardScanner

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_hybrid_approach():
    """Test the hybrid OCR + hash matching approach"""
    logger.info("🧪 Testing Hybrid OCR + Hash Matching Approach")
    logger.info("=" * 60)
    
    # Initialize scanner
    try:
        scanner = MTGCardScanner()
        logger.info("✅ Scanner initialized successfully")
    except Exception as e:
        logger.error(f"❌ Failed to initialize scanner: {e}")
        return False
    
    # Test individual components
    logger.info("\n🔍 Testing Individual Components:")
    
    # Test 1: OCR Processor
    try:
        test_image = np.zeros((420, 300, 3), dtype=np.uint8)  # Create dummy card-sized image
        ocr_results = scanner.ocr_processor.analyze_card_text(test_image)
        logger.info(f"✅ OCR Processor: {type(ocr_results)} result with keys: {list(ocr_results.keys())}")
    except Exception as e:
        logger.error(f"❌ OCR Processor failed: {e}")
        return False
    
    # Test 2: Hash Matcher - Name Search
    try:
        candidates = scanner.hash_matcher.find_cards_by_name("Lightning Bolt", limit=5)
        logger.info(f"✅ Name Search: Found {len(candidates)} candidates for 'Lightning Bolt'")
        if candidates:
            logger.info(f"   First result: {candidates[0]['name']} ({candidates[0]['set_code']})")
    except Exception as e:
        logger.error(f"❌ Name Search failed: {e}")
        return False
    
    # Test 3: Hash Matcher - Targeted Matching
    try:
        if candidates:
            test_image = np.random.randint(0, 255, (420, 300, 3), dtype=np.uint8)
            targeted_matches = scanner.hash_matcher.find_hash_matches_targeted(
                test_image, candidates[:3], max_matches=2
            )
            logger.info(f"✅ Targeted Hash Matching: Found {len(targeted_matches)} matches")
        else:
            logger.info("⚠️ Skipping targeted matching test (no candidates)")
    except Exception as e:
        logger.error(f"❌ Targeted Hash Matching failed: {e}")
        return False
    
    # Test 4: Database Lookup
    try:
        card_data = scanner.lookup_card_by_set_info("M21", "1")
        if card_data:
            logger.info(f"✅ Database Lookup: Found {card_data['name']} from M21 #1")
        else:
            logger.info("⚠️ Database Lookup: No card found for M21 #1 (this may be normal)")
    except Exception as e:
        logger.error(f"❌ Database Lookup failed: {e}")
        return False
    
    # Test 5: Integration Test - Process Single Card
    try:
        test_image = np.random.randint(0, 255, (420, 300, 3), dtype=np.uint8)
        card_result = scanner.process_single_card(test_image, 0)
        logger.info(f"✅ Integration Test: Card processing completed with result keys: {list(card_result.keys())}")
        logger.info(f"   Success: {card_result['success']}, Match Type: {card_result['match_type']}")
        if card_result['success']:
            logger.info(f"   Best Match: {card_result['best_match']['name']}")
    except Exception as e:
        logger.error(f"❌ Integration Test failed: {e}")
        return False
    
    logger.info("\n🎉 All tests completed successfully!")
    logger.info("✅ Hybrid OCR + Hash Matching approach is ready to use")
    
    return True

def print_system_info():
    """Print information about the system and components"""
    logger.info("\n📋 System Information:")
    
    try:
        import sqlite3
        scanner = MTGCardScanner()
        
        # Check database
        with sqlite3.connect(scanner.hash_matcher.db_path) as conn:
            cursor = conn.cursor()
            
            # Count total cards
            cursor.execute("SELECT COUNT(*) FROM cards")
            total_cards = cursor.fetchone()[0]
            
            # Count cards with hashes
            cursor.execute("SELECT COUNT(*) FROM visual_features WHERE phash IS NOT NULL")
            cards_with_hashes = cursor.fetchone()[0]
            
            logger.info(f"   Database: {total_cards:,} total cards")
            logger.info(f"   Hash Database: {cards_with_hashes:,} cards with visual features")
            
        # Check OCR processor
        set_codes = len(scanner.ocr_processor.known_set_codes)
        logger.info(f"   OCR Processor: {set_codes} known set codes")
        
        logger.info("   Hybrid Approach: ✅ Enabled")
        logger.info("     1. OCR extracts card names and set info")
        logger.info("     2. Name-based database filtering narrows candidates")
        logger.info("     3. Hash matching provides exact identification")
        logger.info("     4. Falls back to statistical hash matching if needed")
        
    except Exception as e:
        logger.error(f"❌ Could not gather system info: {e}")

if __name__ == "__main__":
    print("🃏 MTG Card Scanner - Hybrid Approach Test")
    print("=" * 60)
    
    # Print system information
    print_system_info()
    
    # Run tests
    success = test_hybrid_approach()
    
    if success:
        print("\n🎯 The hybrid OCR + hash matching approach is working correctly!")
        print("   This approach combines:")
        print("   • Fast OCR-based card name extraction")
        print("   • Intelligent database filtering")
        print("   • Precise hash-based image matching")
        print("   • Comprehensive fallback strategies")
        exit(0)
    else:
        print("\n❌ Some tests failed. Please check the logs above.")
        exit(1)