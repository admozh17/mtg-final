#!/usr/bin/env python3
"""
OCR Processor - Tesseract-based text extraction for MTG cards
Focuses on extracting set codes and collector numbers from bottom-left region
"""

import cv2
import numpy as np
import pytesseract
import re
import logging
from typing import Dict, List, Optional, Tuple
import json

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OCRProcessor:
    """Extract text information from MTG cards using Tesseract OCR"""
    
    def __init__(self):
        # Tesseract configuration
        self.tesseract_config = '--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/•·'
        
        # MTG set code patterns (3-4 characters, all caps)
        self.set_code_pattern = re.compile(r'\b[A-Z]{2,4}\b')
        
        # Collector number patterns
        self.collector_number_pattern = re.compile(r'\b\d{1,4}[A-Z]?\b')
        
        # Known MTG set codes for validation
        self.known_set_codes = set()
        self.load_known_set_codes()
        
    def load_known_set_codes(self):
        """Load known MTG set codes from database or hardcoded list"""
        # This would ideally load from the database, but for now use common sets
        common_sets = [
            'LEA', 'LEB', 'UNL', 'CED', 'CEI', 'ARN', 'ATQ', 'LEG', 'DRK', 'FEM',
            'ICE', 'HML', 'ALL', 'CSP', 'MIR', 'VIS', 'WTH', 'TMP', 'STH', 'EXO',
            'USG', 'ULG', 'UDS', 'MMQ', 'NEM', 'PCY', 'INV', 'PLS', 'APC', 'ODY',
            'TOR', 'JUD', 'ONS', 'LGN', 'SCG', 'MRD', 'DST', 'BOK', 'SOK', 'RAV',
            'GPT', 'DIS', 'TSP', 'PLC', 'FUT', 'LRW', 'MOR', 'SHM', 'EVE', 'ALA',
            'CON', 'ARB', 'ZEN', 'WWK', 'ROE', 'SOM', 'MBS', 'NPH', 'ISD', 'DKA',
            'AVR', 'RTR', 'GTC', 'DGM', 'THS', 'BNG', 'JOU', 'KTK', 'FRF', 'DTK',
            'BFZ', 'OGW', 'SOI', 'EMN', 'KLD', 'AER', 'AKH', 'HOU', 'XLN', 'RIX',
            'DOM', 'M19', 'GRN', 'RNA', 'WAR', 'M20', 'ELD', 'THB', 'IKO', 'M21',
            'ZNR', 'KHM', 'STX', 'MH2', 'AFR', 'MID', 'VOW', 'NEO', 'SNC', 'CLB',
            'DMU', 'BRO', 'ONE', 'MOM', 'MAT', 'WOE', 'LCI', 'MKM', 'OTJ', 'BLB'
        ]
        self.known_set_codes.update(common_sets)
        logger.info(f"Loaded {len(self.known_set_codes)} known set codes")
    
    def preprocess_for_ocr(self, image: np.ndarray) -> np.ndarray:
        """Preprocess image for better OCR results"""
        # Convert to grayscale
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()
        
        # Resize for better OCR (tesseract works best with text height 20-40 pixels)
        height, width = gray.shape
        if height < 200:
            scale_factor = 200 / height
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            gray = cv2.resize(gray, (new_width, new_height), interpolation=cv2.INTER_CUBIC)
        
        # Apply contrast enhancement
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        
        # Apply slight blur to reduce noise
        blurred = cv2.GaussianBlur(enhanced, (3, 3), 0)
        
        # Threshold to create clean binary image
        _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        return binary
    
    def extract_bottom_left_region(self, image: np.ndarray, region_size: float = 0.15) -> np.ndarray:
        """Extract bottom-left region where set info is typically located"""
        height, width = image.shape[:2]
        
        # Define bottom-left region
        region_height = int(height * region_size)
        region_width = int(width * region_size * 2)  # Slightly wider for set code
        
        # Extract region from bottom-left corner
        start_y = height - region_height
        end_y = height
        start_x = 0
        end_x = min(region_width, width)
        
        region = image[start_y:end_y, start_x:end_x]
        
        return region
    
    def extract_card_name_region(self, image: np.ndarray) -> np.ndarray:
        """Extract the top region where card name is typically located"""
        height, width = image.shape[:2]
        
        # Card name is usually in the top 15-25% of the card
        name_region_height = int(height * 0.25)
        
        # Extract from top of card, leave some margin from edges
        margin_x = int(width * 0.05)  # 5% margin from sides
        margin_y = int(height * 0.03)  # 3% margin from top
        
        start_y = margin_y
        end_y = name_region_height
        start_x = margin_x
        end_x = width - margin_x
        
        region = image[start_y:end_y, start_x:end_x]
        return region
    
    def extract_text_from_region(self, region: np.ndarray, preprocess: bool = True) -> str:
        """Extract text from a specific region using OCR"""
        if preprocess:
            processed_region = self.preprocess_for_ocr(region)
        else:
            processed_region = region
        
        try:
            # Use different OCR config for card names (allow more characters)
            name_config = '--oem 3 --psm 8 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789,\'-. '
            text = pytesseract.image_to_string(processed_region, config=name_config)
            return text.strip()
        except Exception as e:
            logger.error(f"OCR extraction failed: {e}")
            return ""
    
    def extract_text_regions(self, image: np.ndarray) -> Dict[str, np.ndarray]:
        """Extract different text regions from the card"""
        regions = {}
        
        # Bottom-left region for set code and collector number
        regions['bottom_left'] = self.extract_bottom_left_region(image)
        
        # Could add more regions like:
        # - Bottom-right for artist info
        # - Top for card name
        # - Center for rules text
        
        return regions
    
    def perform_ocr(self, image: np.ndarray) -> str:
        """Perform OCR on preprocessed image"""
        try:
            preprocessed = self.preprocess_for_ocr(image)
            text = pytesseract.image_to_string(preprocessed, config=self.tesseract_config)
            return text.strip()
        except Exception as e:
            logger.warning(f"OCR failed: {e}")
            return ""
    
    def extract_set_code(self, text: str) -> Optional[str]:
        """Extract MTG set code from OCR text"""
        # Find all potential set codes
        matches = self.set_code_pattern.findall(text.upper())
        
        # Filter by known set codes
        for match in matches:
            if match in self.known_set_codes:
                return match
        
        # If no known set code found, return the first match that looks like a set code
        for match in matches:
            if 2 <= len(match) <= 4:  # Valid length range
                return match
        
        return None
    
    def extract_collector_number(self, text: str) -> Optional[str]:
        """Extract collector number from OCR text"""
        matches = self.collector_number_pattern.findall(text)
        
        # Return the first reasonable match
        for match in matches:
            # Exclude years (1993-2025) and very high numbers (>1000)
            try:
                num_part = int(re.match(r'\d+', match).group())
                if 1900 <= num_part <= 2025:  # Likely a year
                    continue
                if num_part > 1000:  # Unreasonably high collector number
                    continue
                return match
            except (ValueError, AttributeError):
                continue
        
        return None
    
    
    def analyze_card_text(self, image: np.ndarray) -> Dict[str, any]:
        """Enhanced OCR analysis that extracts card name and other text"""
        results = {
            'card_name': None,
            'card_name_confidence': 0.0,
            'set_code': None,
            'collector_number': None,
            'raw_text': {},
            'success': False,
            'confidence': 0.0
        }
        
        try:
            # Extract card name from top region
            name_region = self.extract_card_name_region(image)
            if name_region.size > 0:
                card_name_text = self.extract_text_from_region(name_region)
                if card_name_text:
                    # Clean up the card name
                    cleaned_name = self.clean_card_name(card_name_text)
                    if cleaned_name:
                        results['card_name'] = cleaned_name
                        results['card_name_confidence'] = 0.8  # High confidence if we extracted something
                        results['raw_text']['card_name'] = card_name_text
                        logger.info(f"Extracted card name: '{cleaned_name}'")
            
            # Extract set info from bottom-left
            bottom_region = self.extract_bottom_left_region(image)
            if bottom_region.size > 0:
                set_text = self.extract_text_from_region(bottom_region)
                if set_text:
                    results['raw_text']['bottom_left'] = set_text
                    
                    # Extract set code and collector number
                    set_code = self.extract_set_code(set_text)
                    collector_number = self.extract_collector_number(set_text)
                    
                    if set_code:
                        results['set_code'] = set_code
                    if collector_number:
                        results['collector_number'] = collector_number
            
            # Calculate overall confidence
            confidence = 0.0
            if results['card_name']:
                confidence += 0.6
            if results['set_code'] and results['set_code'] in self.known_set_codes:
                confidence += 0.3
            if results['collector_number']:
                confidence += 0.1
            
            results['confidence'] = confidence
            results['success'] = confidence >= 0.3  # Lower threshold, prioritize card name
            
            logger.info(f"Enhanced OCR analysis complete. Success: {results['success']}, "
                       f"Name: {results['card_name']}, Confidence: {confidence:.2f}")
            
        except Exception as e:
            logger.error(f"Enhanced OCR analysis failed: {e}")
            results['error'] = str(e)
        
        return results
    
    def clean_card_name(self, raw_name: str) -> str:
        """Clean and normalize extracted card name"""
        if not raw_name:
            return ""
        
        # Remove extra whitespace and normalize
        cleaned = ' '.join(raw_name.split())
        
        # Remove common OCR artifacts
        cleaned = cleaned.replace('|', 'I')  # Common OCR mistake
        cleaned = cleaned.replace('0', 'O')   # Zero to O in names
        cleaned = cleaned.replace('5', 'S')   # 5 to S in names
        
        # Capitalize properly (title case)
        cleaned = cleaned.title()
        
        # Handle common MTG naming patterns
        cleaned = cleaned.replace(' Of ', ' of ')
        cleaned = cleaned.replace(' The ', ' the ')
        cleaned = cleaned.replace(' And ', ' and ')
        
        return cleaned.strip()
    
    def validate_card_identification(self, set_code: str, collector_number: str) -> bool:
        """Validate if set code and collector number combination is reasonable"""
        if not set_code or not collector_number:
            return False
        
        # Basic validation
        if set_code not in self.known_set_codes:
            logger.warning(f"Unknown set code: {set_code}")
            return False
        
        # Check collector number format
        if not self.collector_number_pattern.match(collector_number):
            logger.warning(f"Invalid collector number format: {collector_number}")
            return False
        
        return True
    
    def create_debug_visualization(self, image: np.ndarray, results: Dict[str, any]) -> np.ndarray:
        """Create visualization showing OCR regions and results"""
        vis_image = image.copy()
        
        # Draw bottom-left region
        height, width = image.shape[:2]
        region_height = int(height * 0.15)
        region_width = int(width * 0.3)
        
        # Draw rectangle around OCR region
        cv2.rectangle(vis_image, 
                     (0, height - region_height), 
                     (region_width, height), 
                     (0, 255, 0), 2)
        
        # Add text annotations
        y_pos = 30
        if results['set_code']:
            cv2.putText(vis_image, f"Set: {results['set_code']}", 
                       (10, y_pos), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            y_pos += 30
        
        if results['collector_number']:
            cv2.putText(vis_image, f"Number: {results['collector_number']}", 
                       (10, y_pos), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            y_pos += 30
        
        cv2.putText(vis_image, f"Confidence: {results['confidence']:.2f}", 
                   (10, y_pos), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
        
        return vis_image

def main():
    """Test the OCR processor"""
    import sys
    
    if len(sys.argv) != 2:
        print("Usage: python ocr_processor.py <card_image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔤 Analyzing text in {image_path}...")
    
    # Process with OCR
    processor = OCRProcessor()
    results = processor.analyze_card_text(image)
    
    # Display results
    print(f"\n📊 OCR Results:")
    print(f"Success: {results['success']}")
    print(f"Confidence: {results['confidence']:.2f}")
    
    if results['set_code']:
        print(f"Set Code: {results['set_code']}")
    
    if results['collector_number']:
        print(f"Collector Number: {results['collector_number']}")
    
    print(f"\nRaw OCR Text:")
    for region, text in results['raw_text'].items():
        print(f"  {region}: '{text}'")
    
    # Save debug visualization
    debug_image = processor.create_debug_visualization(image, results)
    debug_path = "ocr_debug.jpg"
    cv2.imwrite(debug_path, debug_image)
    print(f"\nSaved debug visualization to: {debug_path}")
    
    return 0

if __name__ == '__main__':
    exit(main())