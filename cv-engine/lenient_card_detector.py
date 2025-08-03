#!/usr/bin/env python3
"""
Lenient Card Detector - More aggressive card detection with relaxed parameters
Designed to catch cards that the standard detector might miss
"""

import cv2
import numpy as np
from shapely.geometry import Polygon
import logging
from typing import List, Tuple, Optional
from card_detector import CardCandidate

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class LenientCardDetector:
    """More aggressive card detection with relaxed parameters"""
    
    def __init__(self):
        # Much more lenient parameters
        self.min_card_area_ratio = 0.005   # Minimum 0.5% of image area (was 1%)
        self.max_card_area_ratio = 0.95    # Maximum 95% of image area (was 80%)
        self.aspect_ratio_range = (0.4, 1.2)  # Much wider range (was 0.6-0.8)
        
        # Multiple CLAHE configurations for different lighting conditions
        self.clahe_configs = [
            cv2.createCLAHE(clipLimit=1.0, tileGridSize=(4, 4)),   # Gentle
            cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)),   # Standard
            cv2.createCLAHE(clipLimit=3.0, tileGridSize=(16, 16)), # Aggressive
        ]
        
        # Multiple preprocessing strategies
        self.preprocessing_strategies = [
            'standard',
            'high_contrast',
            'edge_enhanced',
            'adaptive_bilateral'
        ]
        
    def preprocess_image_standard(self, image: np.ndarray) -> np.ndarray:
        """Standard preprocessing"""
        # Resize to reasonable size
        height, width = image.shape[:2]
        max_dimension = 1200  # Slightly larger than before
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
        
        # Apply CLAHE in LAB color space
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe_configs[1].apply(l)  # Standard CLAHE
        enhanced = cv2.merge([l, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        return enhanced
    
    def preprocess_image_high_contrast(self, image: np.ndarray) -> np.ndarray:
        """High contrast preprocessing for low-contrast cards"""
        # Resize
        height, width = image.shape[:2]
        max_dimension = 1200
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
        
        # Convert to LAB and enhance contrast more aggressively
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        
        # Apply aggressive CLAHE
        l = self.clahe_configs[2].apply(l)
        
        # Additional contrast stretching
        l = cv2.normalize(l, None, 0, 255, cv2.NORM_MINMAX)
        
        enhanced = cv2.merge([l, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        return enhanced
    
    def preprocess_image_edge_enhanced(self, image: np.ndarray) -> np.ndarray:
        """Edge-enhanced preprocessing"""
        # Resize
        height, width = image.shape[:2]
        max_dimension = 1200
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
        
        # Apply bilateral filter to reduce noise while keeping edges
        filtered = cv2.bilateralFilter(image, 9, 75, 75)
        
        # Convert to LAB and enhance
        lab = cv2.cvtColor(filtered, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe_configs[1].apply(l)
        
        # Create edge mask and enhance edges
        edges = cv2.Canny(l, 50, 150)
        kernel = np.ones((3,3), np.uint8)
        edges = cv2.dilate(edges, kernel, iterations=1)
        
        # Enhance areas near edges
        l_enhanced = l.copy()
        l_enhanced[edges > 0] = np.minimum(l_enhanced[edges > 0] + 30, 255)
        
        enhanced = cv2.merge([l_enhanced, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        return enhanced
    
    def preprocess_image_adaptive_bilateral(self, image: np.ndarray) -> np.ndarray:
        """Adaptive bilateral filtering"""
        # Resize
        height, width = image.shape[:2]
        max_dimension = 1200
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
        
        # Multiple bilateral filter passes with different parameters
        filtered = image.copy()
        filtered = cv2.bilateralFilter(filtered, 5, 50, 50)
        filtered = cv2.bilateralFilter(filtered, 7, 75, 75)
        
        # Apply gentle CLAHE
        lab = cv2.cvtColor(filtered, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe_configs[0].apply(l)  # Gentle CLAHE
        
        enhanced = cv2.merge([l, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        return enhanced
    
    def find_contours_multi_threshold(self, image: np.ndarray) -> List[np.ndarray]:
        """Find contours using multiple threshold strategies"""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        all_contours = []
        
        # Strategy 1: Adaptive threshold with multiple block sizes
        for block_size in [11, 21, 31, 51]:
            try:
                thresh = cv2.adaptiveThreshold(
                    gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                    cv2.THRESH_BINARY, block_size, 10
                )
                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                all_contours.extend(contours)
            except:
                continue
        
        # Strategy 2: Global thresholding with Otsu
        _, thresh_otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(thresh_otsu, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        all_contours.extend(contours)
        
        # Strategy 3: Multiple global thresholds
        for threshold_val in [100, 127, 150, 180]:
            _, thresh = cv2.threshold(gray, threshold_val, 255, cv2.THRESH_BINARY)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            all_contours.extend(contours)
        
        # Strategy 4: Edge-based contours
        edges = cv2.Canny(gray, 50, 150)
        kernel = np.ones((3,3), np.uint8)
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        all_contours.extend(contours)
        
        return all_contours
    
    def find_contours_rgb_channels(self, image: np.ndarray) -> List[np.ndarray]:
        """Find contours in individual RGB channels with multiple thresholds"""
        all_contours = []
        
        for i, channel_name in enumerate(['Blue', 'Green', 'Red']):
            channel = image[:, :, i]
            
            # Apply CLAHE to each channel
            for clahe_config in self.clahe_configs:
                enhanced_channel = clahe_config.apply(channel)
                
                # Multiple thresholds per channel
                for threshold_val in [80, 110, 140, 170]:
                    _, thresh = cv2.threshold(enhanced_channel, threshold_val, 255, cv2.THRESH_BINARY)
                    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    all_contours.extend(contours)
        
        return all_contours
    
    def is_card_shaped_lenient(self, polygon: Polygon, image_area: int) -> bool:
        """More lenient card shape detection"""
        if polygon is None or not polygon.is_valid:
            return False
        
        area = polygon.area
        
        # Check area constraints (much more lenient)
        area_ratio = area / image_area
        if area_ratio < self.min_card_area_ratio or area_ratio > self.max_card_area_ratio:
            return False
        
        # Get bounding box to check aspect ratio
        bounds = polygon.bounds
        width = bounds[2] - bounds[0]
        height = bounds[3] - bounds[1]
        
        if width <= 0 or height <= 0:
            return False
        
        aspect_ratio = min(width, height) / max(width, height)
        
        # Much more lenient aspect ratio check
        if not (self.aspect_ratio_range[0] <= aspect_ratio <= self.aspect_ratio_range[1]):
            return False
        
        # More lenient polygon complexity check
        perimeter = polygon.length
        area_to_perimeter_ratio = area / (perimeter ** 2) if perimeter > 0 else 0
        
        # Very lenient complexity check
        if area_to_perimeter_ratio < 0.01 or area_to_perimeter_ratio > 0.2:
            return False
        
        return True
    
    def get_bounding_quadrilateral_flexible(self, contour: np.ndarray) -> Optional[Polygon]:
        """More flexible quadrilateral extraction"""
        try:
            # Try multiple approximation methods
            
            # Method 1: Standard convex hull + simplification
            hull = cv2.convexHull(contour)
            if len(hull) >= 4:
                hull_points = hull.reshape(-1, 2)
                polygon = Polygon(hull_points)
                if polygon.is_valid:
                    simplified = self.simplify_polygon_flexible(polygon)
                    if simplified and simplified.is_valid:
                        return simplified
            
            # Method 2: Douglas-Peucker approximation with multiple epsilons
            for epsilon_factor in [0.01, 0.02, 0.03, 0.05]:
                epsilon = epsilon_factor * cv2.arcLength(contour, True)
                approx = cv2.approxPolyDP(contour, epsilon, True)
                
                if len(approx) >= 4:
                    approx_points = approx.reshape(-1, 2)
                    polygon = Polygon(approx_points)
                    if polygon.is_valid:
                        simplified = self.simplify_polygon_flexible(polygon)
                        if simplified and simplified.is_valid:
                            return simplified
            
            # Method 3: Minimum area rectangle
            rect = cv2.minAreaRect(contour)
            box = cv2.boxPoints(rect)
            box = np.int0(box)
            polygon = Polygon(box)
            if polygon.is_valid:
                return polygon
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to get bounding quadrilateral: {e}")
            return None
    
    def simplify_polygon_flexible(self, polygon: Polygon, target_points: int = 4) -> Optional[Polygon]:
        """Flexible polygon simplification"""
        try:
            coords = np.array(polygon.exterior.coords)[:-1]  # Remove duplicate last point
            
            if len(coords) <= target_points:
                return polygon
            
            # Try different simplification approaches
            
            # Approach 1: Remove points with smallest angles
            while len(coords) > target_points:
                if len(coords) <= 3:
                    break
                
                angles = []
                for i in range(len(coords)):
                    prev_i = (i - 1) % len(coords)
                    next_i = (i + 1) % len(coords)
                    
                    v1 = coords[prev_i] - coords[i]
                    v2 = coords[next_i] - coords[i]
                    
                    # Calculate angle
                    cos_angle = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-8)
                    angle = np.arccos(np.clip(cos_angle, -1, 1))
                    angles.append(angle)
                
                # Remove point with smallest angle (most "redundant")
                min_angle_idx = np.argmin(angles)
                coords = np.delete(coords, min_angle_idx, axis=0)
            
            simplified_polygon = Polygon(coords)
            if simplified_polygon.is_valid:
                return simplified_polygon
            
            return None
            
        except Exception as e:
            logger.warning(f"Polygon simplification failed: {e}")
            return None
    
    def detect_cards(self, image: np.ndarray) -> List[CardCandidate]:
        """Detect cards using multiple strategies with lenient parameters"""
        logger.info("Starting lenient card detection...")
        
        image_area = image.shape[0] * image.shape[1]
        all_candidates = []
        
        # Try multiple preprocessing strategies
        for strategy in self.preprocessing_strategies:
            logger.info(f"Trying preprocessing strategy: {strategy}")
            
            # Apply preprocessing
            if strategy == 'standard':
                processed_image = self.preprocess_image_standard(image.copy())
            elif strategy == 'high_contrast':
                processed_image = self.preprocess_image_high_contrast(image.copy())
            elif strategy == 'edge_enhanced':
                processed_image = self.preprocess_image_edge_enhanced(image.copy())
            elif strategy == 'adaptive_bilateral':
                processed_image = self.preprocess_image_adaptive_bilateral(image.copy())
            else:
                continue
            
            # Try multiple contour detection methods
            contour_methods = [
                ('multi_threshold', self.find_contours_multi_threshold),
                ('rgb_channels', self.find_contours_rgb_channels)
            ]
            
            for method_name, contour_func in contour_methods:
                try:
                    contours = contour_func(processed_image)
                    
                    # Sort by area (largest first)
                    contours = sorted(contours, key=cv2.contourArea, reverse=True)
                    
                    logger.info(f"Found {len(contours)} contours with {strategy}+{method_name}")
                    
                    # Check top contours
                    for i, contour in enumerate(contours[:50]):  # Check more contours
                        if cv2.contourArea(contour) < 100:  # Skip tiny contours
                            continue
                        
                        # Get bounding quadrilateral
                        polygon = self.get_bounding_quadrilateral_flexible(contour)
                        
                        if polygon is None:
                            continue
                        
                        # Check if it looks like a card (lenient)
                        if not self.is_card_shaped_lenient(polygon, image_area):
                            continue
                        
                        # Apply perspective transform
                        from card_detector import CardDetector  # Import here to avoid circular import
                        temp_detector = CardDetector()
                        card_image = temp_detector.four_point_transform(processed_image, polygon)
                        
                        if card_image is None:
                            continue
                        
                        # Calculate confidence (more generous)
                        area_ratio = polygon.area / image_area
                        base_confidence = min(1.0, area_ratio * 5)  # More generous scaling
                        
                        # Bonus for larger contours
                        size_bonus = min(0.3, cv2.contourArea(contour) / 50000)
                        confidence = min(1.0, base_confidence + size_bonus)
                        
                        candidate = CardCandidate(card_image, polygon, confidence)
                        all_candidates.append(candidate)
                        
                        logger.info(f"Found card candidate with {strategy}+{method_name} "
                                  f"(area: {area_ratio:.2%}, confidence: {confidence:.2f})")
                        
                except Exception as e:
                    logger.warning(f"Strategy {strategy}+{method_name} failed: {e}")
                    continue
        
        # Remove duplicates (more lenient overlap check)
        unique_candidates = self.remove_duplicate_candidates_lenient(all_candidates)
        
        # Sort by confidence
        unique_candidates.sort(key=lambda x: x.confidence, reverse=True)
        
        logger.info(f"Lenient detection result: {len(unique_candidates)} unique card candidates")
        
        return unique_candidates
    
    def remove_duplicate_candidates_lenient(self, candidates: List[CardCandidate]) -> List[CardCandidate]:
        """Remove candidates with more lenient overlap detection"""
        if len(candidates) <= 1:
            return candidates
        
        unique_candidates = []
        
        for candidate in candidates:
            is_duplicate = False
            
            for existing in unique_candidates:
                try:
                    intersection = candidate.polygon.intersection(existing.polygon)
                    intersection_area = intersection.area
                    
                    # More lenient overlap threshold
                    overlap_ratio = intersection_area / min(candidate.polygon.area, existing.polygon.area)
                    
                    if overlap_ratio > 0.3:  # 30% overlap threshold (was 50%)
                        is_duplicate = True
                        # Keep the one with higher confidence
                        if candidate.confidence > existing.confidence:
                            unique_candidates.remove(existing)
                            break
                        else:
                            break
                            
                except Exception:
                    continue
            
            if not is_duplicate:
                unique_candidates.append(candidate)
        
        return unique_candidates

def main():
    """Test the lenient card detector"""
    import sys
    
    if len(sys.argv) != 2:
        print("Usage: python lenient_card_detector.py <image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Testing lenient card detection on {image_path}...")
    
    # Test both detectors
    from card_detector import CardDetector
    
    print(f"\n📊 Standard detector:")
    standard_detector = CardDetector()
    standard_candidates = standard_detector.detect_cards(image)
    print(f"   Found {len(standard_candidates)} candidates")
    
    print(f"\n📊 Lenient detector:")
    lenient_detector = LenientCardDetector()
    lenient_candidates = lenient_detector.detect_cards(image)
    print(f"   Found {len(lenient_candidates)} candidates")
    
    # Save results
    for i, candidate in enumerate(lenient_candidates):
        output_path = f"lenient_card_{i+1}.jpg"
        cv2.imwrite(output_path, candidate.image)
        print(f"   Card {i+1}: confidence={candidate.confidence:.3f}, saved to {output_path}")
    
    # Create visualization
    if lenient_candidates:
        from card_detector import CardDetector
        temp_detector = CardDetector()
        viz_image = temp_detector.visualize_detection(image, lenient_candidates)
        cv2.imwrite("lenient_detection_result.jpg", viz_image)
        print(f"   Visualization saved to: lenient_detection_result.jpg")
    
    return 0

if __name__ == '__main__':
    exit(main())