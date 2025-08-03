#!/usr/bin/env python3
"""
Card Detector - OpenCV-based MTG card detection and segmentation
Detects card boundaries, applies perspective correction, and segments multiple cards
Enhanced version of the algorithm from magic_card_detector
"""

import cv2
import numpy as np
from shapely.geometry import Polygon
from shapely.affinity import scale
import logging
from typing import List, Tuple, Optional
import json

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CardCandidate:
    """Represents a detected card candidate in an image"""
    
    def __init__(self, image: np.ndarray, polygon: Polygon, confidence: float = 0.0):
        self.image = image
        self.polygon = polygon
        self.confidence = confidence
        self.is_recognized = False
        self.recognition_results = {}
        self.match_type = 'unknown'
        
    def get_area_fraction(self, total_image_area: int) -> float:
        """Get the fraction of total image area this card occupies"""
        return self.polygon.area / total_image_area if total_image_area > 0 else 0.0

class CardDetector:
    """OpenCV-based card detection and segmentation"""
    
    def __init__(self):
        self.min_card_area_ratio = 0.01  # Minimum 1% of image area
        self.max_card_area_ratio = 0.8   # Maximum 80% of image area
        self.aspect_ratio_range = (0.6, 0.8)  # MTG cards are ~63mm x 88mm
        
        # CLAHE for contrast enhancement
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        
    def preprocess_image(self, image: np.ndarray) -> np.ndarray:
        """Apply preprocessing: resize to 1000px max and CLAHE normalization"""
        # Step 1: Resize to maximum 1000 pixels on longer edge
        height, width = image.shape[:2]
        max_dimension = 1000  # As specified in requirements
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
            logger.info(f"Resized image from {width}x{height} to {new_width}x{new_height}")
        
        # Step 2: Apply CLAHE normalization in LAB color space
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe.apply(l)
        enhanced = cv2.merge([l, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        logger.info("Applied CLAHE normalization for lighting conditions")
        return enhanced
    
    def find_contours_adaptive(self, image: np.ndarray) -> List[np.ndarray]:
        """Find contours using adaptive thresholding"""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Adaptive threshold
        filter_size = 1 + 2 * (min(image.shape[0], image.shape[1]) // 20)
        thresh = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, filter_size, 10
        )
        
        # Find contours
        contours, _ = cv2.findContours(thresh, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        return contours
    
    def find_contours_rgb(self, image: np.ndarray) -> List[np.ndarray]:
        """Find contours using RGB channel thresholding"""
        contours = []
        
        # Process each color channel
        for i, channel_name in enumerate(['Blue', 'Green', 'Red']):
            channel = image[:, :, i]
            channel = self.clahe.apply(channel)
            
            _, thresh = cv2.threshold(channel, 110, 255, cv2.THRESH_BINARY)
            
            channel_contours, _ = cv2.findContours(
                thresh, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE
            )
            contours.extend(channel_contours)
        
        return contours
    
    def order_polygon_points(self, points: np.ndarray) -> np.ndarray:
        """Order polygon points in counter-clockwise direction"""
        center_x = np.mean(points[:, 0])
        center_y = np.mean(points[:, 1])
        
        angles = np.arctan2(points[:, 1] - center_y, points[:, 0] - center_x)
        sorted_indices = np.argsort(angles)
        
        return points[sorted_indices]
    
    def simplify_polygon(self, polygon: Polygon, max_points: int = 8) -> Polygon:
        """Simplify polygon by removing small segments"""
        coords = np.array(polygon.exterior.coords)[:-1]  # Remove duplicate last point
        
        while len(coords) > 4 and len(coords) > max_points:
            # Find shortest edge
            edge_lengths = []
            for i in range(len(coords)):
                next_i = (i + 1) % len(coords)
                length = np.linalg.norm(coords[next_i] - coords[i])
                edge_lengths.append(length)
            
            # Remove point that creates shortest edge
            min_edge_idx = np.argmin(edge_lengths)
            coords = np.delete(coords, min_edge_idx, axis=0)
        
        return Polygon(coords)
    
    def get_bounding_quadrilateral(self, contour: np.ndarray) -> Optional[Polygon]:
        """Get minimum area bounding quadrilateral for contour"""
        try:
            # Get convex hull
            hull = cv2.convexHull(contour)
            
            if len(hull) < 4:
                return None
            
            # Create polygon from hull
            hull_points = hull.reshape(-1, 2)
            polygon = Polygon(hull_points)
            
            # Simplify to quadrilateral
            simplified = self.simplify_polygon(polygon)
            
            return simplified
            
        except Exception as e:
            logger.warning(f"Failed to get bounding quadrilateral: {e}")
            return None
    
    def is_card_shaped(self, polygon: Polygon, image_area: int) -> bool:
        """Check if polygon has card-like properties"""
        if polygon is None or not polygon.is_valid:
            return False
        
        area = polygon.area
        
        # Check area constraints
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
        
        # Check if aspect ratio is card-like
        if not (self.aspect_ratio_range[0] <= aspect_ratio <= self.aspect_ratio_range[1]):
            return False
        
        # Check polygon complexity (should be roughly rectangular)
        perimeter = polygon.length
        area_to_perimeter_ratio = area / (perimeter ** 2) if perimeter > 0 else 0
        
        # For a rectangle, this ratio should be around 0.0625 (1/16)
        # Allow some tolerance for perspective and rounded corners
        if area_to_perimeter_ratio < 0.03 or area_to_perimeter_ratio > 0.1:
            return False
        
        return True
    
    def four_point_transform(self, image: np.ndarray, polygon: Polygon) -> Optional[np.ndarray]:
        """Apply perspective transform to extract rectangular card"""
        try:
            # Get polygon points
            coords = np.array(polygon.exterior.coords)[:-1]  # Remove duplicate last point
            
            if len(coords) != 4:
                # If not exactly 4 points, approximate with 4 corners
                coords = cv2.approxPolyDP(coords.astype(np.float32), 
                                        0.02 * cv2.arcLength(coords.astype(np.float32), True), 
                                        True).reshape(-1, 2)
                
                if len(coords) != 4:
                    return None
            
            # Order points: top-left, top-right, bottom-right, bottom-left
            coords = self.order_polygon_points(coords)
            
            # Calculate dimensions for output rectangle
            # Use maximum width and height from the quadrilateral
            widths = [
                np.linalg.norm(coords[1] - coords[0]),  # top edge
                np.linalg.norm(coords[2] - coords[3])   # bottom edge
            ]
            heights = [
                np.linalg.norm(coords[3] - coords[0]),  # left edge
                np.linalg.norm(coords[2] - coords[1])   # right edge
            ]
            
            max_width = int(max(widths))
            max_height = int(max(heights))
            
            # Ensure reasonable card proportions
            card_ratio = 88.0 / 63.0  # Standard MTG card ratio
            if max_height / max_width > card_ratio * 1.2:
                max_height = int(max_width * card_ratio)
            elif max_width / max_height > (1/card_ratio) * 1.2:
                max_width = int(max_height / card_ratio)
            
            # Define destination points for rectangle
            dst_points = np.array([
                [0, 0],
                [max_width - 1, 0],
                [max_width - 1, max_height - 1],
                [0, max_height - 1]
            ], dtype=np.float32)
            
            # Calculate perspective transform
            src_points = coords.astype(np.float32)
            transform_matrix = cv2.getPerspectiveTransform(src_points, dst_points)
            
            # Apply transform
            warped = cv2.warpPerspective(image, transform_matrix, (max_width, max_height))
            
            return warped
            
        except Exception as e:
            logger.warning(f"Failed to apply perspective transform: {e}")
            return None
    
    def detect_cards(self, image: np.ndarray) -> List[CardCandidate]:
        """Detect all card candidates in the image"""
        logger.info("Starting card detection...")
        
        # Preprocess image
        processed_image = self.preprocess_image(image.copy())
        image_area = image.shape[0] * image.shape[1]
        
        candidates = []
        
        # Try multiple contour detection methods
        detection_methods = [
            ('adaptive', self.find_contours_adaptive),
            ('rgb', self.find_contours_rgb)
        ]
        
        for method_name, contour_func in detection_methods:
            logger.info(f"Trying {method_name} contour detection...")
            
            contours = contour_func(processed_image)
            contours = sorted(contours, key=cv2.contourArea, reverse=True)
            
            logger.info(f"Found {len(contours)} contours with {method_name} method")
            
            for i, contour in enumerate(contours[:20]):  # Check top 20 largest contours
                # Get bounding quadrilateral
                polygon = self.get_bounding_quadrilateral(contour)
                
                if polygon is None:
                    continue
                
                # Check if it looks like a card
                if not self.is_card_shaped(polygon, image_area):
                    continue
                
                # Apply perspective transform
                card_image = self.four_point_transform(processed_image, polygon)
                
                if card_image is None:
                    continue
                
                # Calculate confidence based on area and shape quality
                area_ratio = polygon.area / image_area
                confidence = min(1.0, area_ratio * 10)  # Simple confidence metric
                
                candidate = CardCandidate(card_image, polygon, confidence)
                candidates.append(candidate)
                
                logger.info(f"Found card candidate {len(candidates)} with {method_name} method "
                          f"(area: {area_ratio:.2%}, confidence: {confidence:.2f})")
        
        # Remove duplicate candidates (similar positions/sizes)
        candidates = self.remove_duplicate_candidates(candidates)
        
        # Sort by confidence
        candidates.sort(key=lambda x: x.confidence, reverse=True)
        
        logger.info(f"Final result: {len(candidates)} unique card candidates detected")
        
        return candidates
    
    def remove_duplicate_candidates(self, candidates: List[CardCandidate]) -> List[CardCandidate]:
        """Remove candidates that significantly overlap"""
        if len(candidates) <= 1:
            return candidates
        
        unique_candidates = []
        
        for candidate in candidates:
            is_duplicate = False
            
            for existing in unique_candidates:
                # Calculate intersection area
                try:
                    intersection = candidate.polygon.intersection(existing.polygon)
                    intersection_area = intersection.area
                    
                    # Check if they overlap significantly
                    overlap_ratio = intersection_area / min(candidate.polygon.area, existing.polygon.area)
                    
                    if overlap_ratio > 0.5:  # 50% overlap threshold
                        is_duplicate = True
                        # Keep the one with higher confidence
                        if candidate.confidence > existing.confidence:
                            unique_candidates.remove(existing)
                            break
                        else:
                            break
                            
                except Exception:
                    # If intersection calculation fails, assume no overlap
                    continue
            
            if not is_duplicate:
                unique_candidates.append(candidate)
        
        return unique_candidates
    
    def visualize_detection(self, image: np.ndarray, candidates: List[CardCandidate]) -> np.ndarray:
        """Draw detected card boundaries on the image"""
        result_image = image.copy()
        
        for i, candidate in enumerate(candidates):
            # Get polygon points
            coords = np.array(candidate.polygon.exterior.coords)[:-1]
            coords = coords.astype(np.int32)
            
            # Draw polygon
            cv2.polylines(result_image, [coords], True, (0, 255, 0), 3)
            
            # Add label
            center_x = int(np.mean(coords[:, 0]))
            center_y = int(np.mean(coords[:, 1]))
            
            label = f"Card {i+1} ({candidate.confidence:.2f})"
            cv2.putText(result_image, label, (center_x - 50, center_y), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        
        return result_image

def main():
    """Test the card detector"""
    import sys
    
    if len(sys.argv) != 2:
        print("Usage: python card_detector.py <image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Detecting cards in {image_path}...")
    
    # Detect cards
    detector = CardDetector()
    candidates = detector.detect_cards(image)
    
    print(f"✅ Detected {len(candidates)} card candidates")
    
    # Show results
    for i, candidate in enumerate(candidates):
        print(f"Card {i+1}: confidence={candidate.confidence:.2f}, "
              f"size={candidate.image.shape[1]}x{candidate.image.shape[0]}")
        
        # Save extracted card image
        output_path = f"card_{i+1}_extracted.jpg"
        cv2.imwrite(output_path, candidate.image)
        print(f"  Saved to: {output_path}")
    
    # Save visualization
    if candidates:
        viz_image = detector.visualize_detection(image, candidates)
        cv2.imwrite("detection_result.jpg", viz_image)
        print("Saved detection visualization to: detection_result.jpg")
    
    return 0

if __name__ == '__main__':
    exit(main())