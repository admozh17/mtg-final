#!/usr/bin/env python3
"""
Improved OCR Processor - Specialized for MTG card text extraction
Focuses on accurate title extraction and database matching
"""

import cv2
import numpy as np
import pytesseract
import re
import logging
from typing import Dict, List, Optional, Tuple
import sqlite3
import json
from difflib import SequenceMatcher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ImprovedOCRProcessor:
    """Advanced OCR processor specifically designed for MTG cards"""
    
    def __init__(self, db_path: str = '../database/mtg_cards.db'):
        self.db_path = db_path
        
        # Load all card names from database for fuzzy matching
        self.card_names = set()
        self.load_card_names()
        
        # OCR configurations for different regions
        self.title_config = '--oem 3 --psm 8 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz,.\'-'
        self.info_config = '--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/'
        
        # Common MTG patterns
        self.set_code_pattern = re.compile(r'\b[A-Z]{2,4}\b')
        self.collector_number_pattern = re.compile(r'\b\d{1,4}[A-Z]?\b')
    
    def load_card_names(self):
        """Load all card names from database for accurate matching"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT DISTINCT name FROM cards ORDER BY name')
                rows = cursor.fetchall()
                
                for row in rows:
                    if row[0]:  # Skip None names
                        self.card_names.add(row[0].strip())
                
                logger.info(f"Loaded {len(self.card_names)} card names for matching")
                
        except Exception as e:
            logger.error(f"Failed to load card names: {e}")
            # Add some common card names as fallback
            self.card_names.update([
                'Lightning Bolt', 'Forest', 'Mountain', 'Island', 'Plains', 'Swamp',
                'Sol Ring', 'Path to Exile', 'Counterspell', 'Dark Ritual'
            ])
    
    def extract_title_region(self, image: np.ndarray) -> np.ndarray:
        """Extract the title region (name bar) from MTG card"""
        h, w = image.shape[:2]
        
        # MTG cards have the title in the top ~3-11% of the card
        # Skip borders on all sides for cleaner text
        title_start = int(h * 0.03)   # Skip the very top border
        title_end = int(h * 0.11)     # End before mana cost area
        left_margin = int(w * 0.05)   # Skip left border
        right_margin = int(w * 0.95)  # Skip right border
        
        title_region = image[title_start:title_end, left_margin:right_margin]
        return title_region
    
    def extract_bottom_info_region(self, image: np.ndarray) -> np.ndarray:
        """Extract bottom region containing set info and type line"""
        h, w = image.shape[:2]
        
        # Bottom ~15% of card contains set info and type line
        info_start = int(h * 0.85)
        info_region = image[info_start:h, 0:w]
        
        return info_region
    
    def preprocess_title_region(self, title_region: np.ndarray) -> np.ndarray:
        """Specialized preprocessing for card title extraction"""
        # Convert to grayscale
        if len(title_region.shape) == 3:
            gray = cv2.cvtColor(title_region, cv2.COLOR_BGR2GRAY)
        else:
            gray = title_region.copy()
        
        # Massive upscaling for better OCR (5x scale)
        scale_factor = 5.0
        scaled_height = int(gray.shape[0] * scale_factor)
        scaled_width = int(gray.shape[1] * scale_factor)
        upscaled = cv2.resize(gray, (scaled_width, scaled_height), interpolation=cv2.INTER_CUBIC)
        
        # Gaussian blur to smooth text edges
        smoothed = cv2.GaussianBlur(upscaled, (3, 3), 0)
        
        # Simple binary threshold approaches
        _, binary_simple = cv2.threshold(smoothed, 127, 255, cv2.THRESH_BINARY)
        _, binary_otsu = cv2.threshold(smoothed, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # Inverted versions (white text on black background works better for OCR)
        binary_inv_simple = 255 - binary_simple
        binary_inv_otsu = 255 - binary_otsu
        
        # Morphological cleanup
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        cleaned_simple = cv2.morphologyEx(binary_inv_simple, cv2.MORPH_CLOSE, kernel)
        cleaned_otsu = cv2.morphologyEx(binary_inv_otsu, cv2.MORPH_CLOSE, kernel)
        
        # Return the versions that work best
        return {
            'simple': binary_inv_simple,
            'otsu': binary_inv_otsu,
            'cleaned_simple': cleaned_simple,
            'cleaned_otsu': cleaned_otsu
        }
    
    def extract_card_title(self, image: np.ndarray) -> Dict:
        """Extract card title using multiple OCR strategies"""
        result = {
            'success': False,
            'card_name': None,
            'confidence': 0.0,
            'raw_texts': [],
            'best_match': None
        }
        
        try:
            # Extract title region
            title_region = self.extract_title_region(image)
            if title_region.size == 0:
                return result
            
            # Preprocess with multiple approaches
            processed_images = self.preprocess_title_region(title_region)
            
            # Try OCR on each processed version
            extracted_texts = []
            
            for method, processed_img in processed_images.items():
                try:
                    # Save debug image
                    cv2.imwrite(f'debug_title_{method}.jpg', processed_img)
                    
                    # Try different PSM modes for this method
                    for psm in [8, 7, 6]:  # Single text line, single text block, single uniform block
                        config = f'--oem 3 --psm {psm}'  # Remove restrictive character whitelist
                        
                        text = pytesseract.image_to_string(processed_img, config=config).strip()
                        if text and len(text) > 1:
                            extracted_texts.append({
                                'text': text,
                                'method': method,
                                'psm': psm,
                                'length': len(text)
                            })
                            
                except Exception as e:
                    logger.debug(f"OCR failed for {method}: {e}")
                    continue
            
            result['raw_texts'] = extracted_texts
            
            if not extracted_texts:
                return result
            
            # Find best match against database
            best_match = self.find_best_card_name_match(extracted_texts)
            
            if best_match:
                result['success'] = True
                result['card_name'] = best_match['name']
                result['confidence'] = best_match['confidence']
                result['best_match'] = best_match
                
                logger.info(f"Title OCR successful: '{best_match['name']}' (confidence: {best_match['confidence']:.3f})")
            else:
                # Even if no good match, return the longest reasonable text
                longest_text = max(extracted_texts, key=lambda x: x['length'])
                if longest_text['length'] >= 3:  # At least 3 characters
                    result['card_name'] = longest_text['text']
                    result['confidence'] = 0.5  # Low confidence
                    logger.info(f"Title OCR partial: '{longest_text['text']}' (no database match)")
            
        except Exception as e:
            logger.error(f"Title extraction failed: {e}")
        
        return result
    
    def find_best_card_name_match(self, extracted_texts: List[Dict]) -> Optional[Dict]:
        """Find best matching card name from database"""
        if not extracted_texts:
            return None
        
        best_match = None
        best_confidence = 0.0
        
        for text_info in extracted_texts:
            text = text_info['text'].strip()
            
            # Skip very short or very long texts
            if len(text) < 2 or len(text) > 50:
                continue
            
            # Try exact match first
            if text in self.card_names:
                return {
                    'name': text,
                    'confidence': 1.0,
                    'match_type': 'exact',
                    'raw_text': text,
                    'method': text_info['method']
                }
            
            # Try case-insensitive exact match
            for card_name in self.card_names:
                if text.lower() == card_name.lower():
                    return {
                        'name': card_name,
                        'confidence': 0.95,
                        'match_type': 'case_insensitive',
                        'raw_text': text,
                        'method': text_info['method']
                    }
            
            # Fuzzy matching for partial matches
            for card_name in self.card_names:
                # Calculate similarity
                similarity = SequenceMatcher(None, text.lower(), card_name.lower()).ratio()
                
                # Also check if one is contained in the other
                containment_bonus = 0
                if text.lower() in card_name.lower() or card_name.lower() in text.lower():
                    containment_bonus = 0.2
                
                # Length bonus - prefer longer texts that provide more context
                length_bonus = min(0.1, len(text) * 0.01)  # Up to 10% bonus for longer texts
                
                total_confidence = similarity + containment_bonus + length_bonus
                
                # For texts longer than 5 characters, be more lenient with threshold
                threshold = 0.7 if len(text) > 5 else 0.8
                
                # Only consider matches above threshold
                if total_confidence > threshold and total_confidence > best_confidence:
                    best_match = {
                        'name': card_name,
                        'confidence': min(total_confidence, 0.95),  # Cap at 95% for fuzzy
                        'match_type': 'fuzzy',
                        'raw_text': text,
                        'similarity': similarity,
                        'length_bonus': length_bonus,
                        'method': text_info['method']
                    }
                    best_confidence = total_confidence
        
        return best_match
    
    def extract_set_info(self, image: np.ndarray) -> Dict:
        """Extract set code and collector number from bottom region"""
        result = {
            'success': False,
            'set_code': None,
            'collector_number': None,
            'raw_text': ''
        }
        
        try:
            # Extract bottom info region
            info_region = self.extract_bottom_info_region(image)
            if info_region.size == 0:
                return result
            
            # Focus on bottom-left corner for set info
            h, w = info_region.shape[:2]
            set_region = info_region[int(h*0.7):h, 0:int(w*0.4)]  # Bottom-left corner
            
            # Preprocess for OCR
            gray = cv2.cvtColor(set_region, cv2.COLOR_BGR2GRAY) if len(set_region.shape) == 3 else set_region
            
            # Upscale
            scale_factor = max(2.0, 20.0 / gray.shape[0])
            scaled = cv2.resize(gray, None, fx=scale_factor, fy=scale_factor, interpolation=cv2.INTER_CUBIC)
            
            # Enhance contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(scaled)
            
            # Binary threshold
            _, binary = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            
            # OCR extraction
            text = pytesseract.image_to_string(binary, config=self.info_config).strip()
            result['raw_text'] = text
            
            if text:
                # Extract set code (2-4 uppercase letters)
                set_matches = self.set_code_pattern.findall(text.upper())
                if set_matches:
                    result['set_code'] = set_matches[0]
                
                # Extract collector number
                number_matches = self.collector_number_pattern.findall(text)
                if number_matches:
                    result['collector_number'] = number_matches[0]
                
                if result['set_code'] or result['collector_number']:
                    result['success'] = True
            
        except Exception as e:
            logger.error(f"Set info extraction failed: {e}")
        
        return result
    
    def analyze_card_text(self, image: np.ndarray) -> Dict:
        """Complete card text analysis focusing on title accuracy"""
        start_time = time.time() if 'time' in globals() else 0
        
        result = {
            'success': False,
            'card_name': None,
            'set_code': None,
            'collector_number': None,
            'confidence': 0.0,
            'raw_text': '',
            'title_analysis': {},
            'set_analysis': {},
            'processing_time': 0.0
        }
        
        try:
            # Extract card title (most important)
            title_result = self.extract_card_title(image)
            result['title_analysis'] = title_result
            
            if title_result['success']:
                result['card_name'] = title_result['card_name']
                result['confidence'] = title_result['confidence']
                result['success'] = True
            
            # Extract set information
            set_result = self.extract_set_info(image)
            result['set_analysis'] = set_result
            
            if set_result['success']:
                if set_result['set_code']:
                    result['set_code'] = set_result['set_code']
                if set_result['collector_number']:
                    result['collector_number'] = set_result['collector_number']
            
            # Combine raw text
            raw_texts = []
            if title_result.get('raw_texts'):
                raw_texts.extend([t['text'] for t in title_result['raw_texts']])
            if set_result.get('raw_text'):
                raw_texts.append(set_result['raw_text'])
            
            result['raw_text'] = ' | '.join(raw_texts)
            
        except Exception as e:
            logger.error(f"Card text analysis failed: {e}")
            result['error'] = str(e)
        
        if 'time' in globals():
            result['processing_time'] = time.time() - start_time
        
        return result

def main():
    """Test the improved OCR processor"""
    import sys
    import time
    
    if len(sys.argv) != 2:
        print("Usage: python improved_ocr_processor.py <image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Testing Improved OCR on {image_path}...")
    print("=" * 60)
    
    # Test the processor
    processor = ImprovedOCRProcessor()
    result = processor.analyze_card_text(image)
    
    # Display results
    print(f"📊 Results:")
    print(f"  Success: {result['success']}")
    print(f"  Card Name: '{result['card_name']}'")
    print(f"  Set Code: {result['set_code']}")
    print(f"  Collector Number: {result['collector_number']}")
    print(f"  Confidence: {result['confidence']:.3f}")
    print(f"  Processing Time: {result.get('processing_time', 0):.2f}s")
    
    # Show title analysis details
    if 'title_analysis' in result:
        title = result['title_analysis']
        print(f"\\n📝 Title Analysis:")
        print(f"  Raw Texts Found: {len(title.get('raw_texts', []))}")
        for i, text_info in enumerate(title.get('raw_texts', [])):
            print(f"    {i+1}. '{text_info['text']}' (method: {text_info['method']}, psm: {text_info['psm']})")
        
        if title.get('best_match'):
            match = title['best_match']
            print(f"  Best Match: '{match['name']}'")
            print(f"  Match Type: {match['match_type']}")
            print(f"  Confidence: {match['confidence']:.3f}")
    
    print(f"\\n🔤 Raw Text: {result['raw_text']}")
    
    return 0 if result['success'] else 1

if __name__ == '__main__':
    import time
    exit(main())