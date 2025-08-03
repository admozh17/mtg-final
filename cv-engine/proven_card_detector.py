#!/usr/bin/env python3
"""
Proven Card Detector - Based on the working magic_card_detector approach
Implements sophisticated segmentation and contour analysis techniques
"""

import cv2
import numpy as np
import logging
from typing import List, Tuple, Optional, Dict
from shapely.geometry import Polygon
from card_detector import CardCandidate

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ProvenCardDetector:
    """Card detection based on proven magic_card_detector techniques"""
    
    def __init__(self):
        # Parameters based on working system
        self.min_contour_area = 5000  # Minimum contour area
        self.max_contour_area = 500000  # Maximum contour area  
        self.min_area_ratio = 0.01  # Minimum 1% of image area
        self.max_area_ratio = 0.8   # Maximum 80% of image area
        
        # Form factor constraints (width/height ratio)
        self.min_form_factor = 0.5  # Cards are roughly rectangular
        self.max_form_factor = 1.5  # Allow some perspective distortion
        
        # Polygon approximation parameters
        self.epsilon_factors = [0.01, 0.02, 0.03, 0.05]  # Multiple approximation levels
        
    def characterize_card_contour(self, contour: np.ndarray, image_area: int) -> Optional[Dict]:
        """
        Characterize a contour to determine if it represents a card
        Based on magic_card_detector's characterize_card_contour function
        """
        try:
            area = cv2.contourArea(contour)
            
            # Basic area checks
            if area < self.min_contour_area or area > self.max_contour_area:
                return None
                
            area_ratio = area / image_area
            if area_ratio < self.min_area_ratio or area_ratio > self.max_area_ratio:
                return None
            
            # Get bounding rectangle
            rect = cv2.minAreaRect(contour)
            box = cv2.boxPoints(rect)
            box = box.astype(np.int32)
            
            # Calculate form factor (aspect ratio)
            (_, _), (width, height), _ = rect
            if width == 0 or height == 0:
                return None
                
            form_factor = max(width, height) / min(width, height)
            if form_factor < self.min_form_factor or form_factor > self.max_form_factor:
                return None
            
            # Try polygon approximation with multiple epsilon values
            best_polygon = None
            best_vertices = 0
            
            for epsilon_factor in self.epsilon_factors:
                epsilon = epsilon_factor * cv2.arcLength(contour, True)
                approx = cv2.approxPolyDP(contour, epsilon, True)
                
                if len(approx) >= 4:  # At least 4 vertices for quadrilateral
                    vertices = len(approx)
                    if 4 <= vertices <= 8:  # Reasonable vertex count for cards
                        if vertices > best_vertices or best_polygon is None:
                            best_polygon = approx
                            best_vertices = vertices
            
            if best_polygon is None:
                # Fallback to minimum area rectangle
                best_polygon = box.reshape(-1, 1, 2)
            
            # Create polygon for validation
            polygon_points = best_polygon.reshape(-1, 2)
            try:
                polygon = Polygon(polygon_points)
                if not polygon.is_valid:
                    return None
            except:
                return None
            
            # Calculate final characteristics
            perimeter = cv2.arcLength(contour, True)
            circularity = 4 * np.pi * area / (perimeter * perimeter) if perimeter > 0 else 0
            
            characteristics = {
                'contour': contour,
                'polygon': best_polygon,
                'area': area,
                'area_ratio': area_ratio,
                'form_factor': form_factor,
                'vertices': best_vertices,
                'circularity': circularity,
                'perimeter': perimeter,
                'confidence': self.calculate_card_confidence(area_ratio, form_factor, circularity, best_vertices)
            }
            
            return characteristics
            
        except Exception as e:
            logger.warning(f"Contour characterization failed: {e}")
            return None
    
    def calculate_card_confidence(self, area_ratio: float, form_factor: float, 
                                 circularity: float, vertices: int) -> float:
        """Calculate confidence that a contour represents a card"""
        confidence = 0.0
        
        # Area ratio scoring (larger cards get higher scores)
        if 0.05 <= area_ratio <= 0.4:
            confidence += 0.3
        elif 0.02 <= area_ratio <= 0.6:
            confidence += 0.2
        else:
            confidence += 0.1
        
        # Form factor scoring (card-like aspect ratios)
        if 0.6 <= form_factor <= 0.8:  # Typical card ratio
            confidence += 0.3
        elif 0.5 <= form_factor <= 1.0:  # Acceptable range
            confidence += 0.2
        else:
            confidence += 0.1
        
        # Vertex count scoring (4 vertices is ideal for cards)
        if vertices == 4:
            confidence += 0.2
        elif 4 <= vertices <= 6:
            confidence += 0.15
        else:
            confidence += 0.05
        
        # Circularity scoring (cards should not be too circular)
        if 0.1 <= circularity <= 0.3:
            confidence += 0.2
        elif circularity < 0.5:
            confidence += 0.1
        
        return min(1.0, confidence)
    
    def segment_image_adaptive(self, image: np.ndarray) -> List[np.ndarray]:
        """
        Adaptive segmentation based on magic_card_detector's approach
        Uses multiple threshold strategies
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        all_contours = []
        
        # Strategy 1: Adaptive thresholding with multiple parameters
        for block_size in [11, 21, 31, 51, 71]:
            for c_value in [2, 5, 10, 15]:
                try:
                    thresh = cv2.adaptiveThreshold(
                        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                        cv2.THRESH_BINARY, block_size, c_value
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
        for threshold in [80, 100, 120, 140, 160, 180]:
            _, thresh = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            all_contours.extend(contours)
        
        return all_contours
    
    def segment_image_rgb_channels(self, image: np.ndarray) -> List[np.ndarray]:
        """
        RGB channel-based segmentation from magic_card_detector
        """
        all_contours = []
        
        # Process each color channel
        for channel_idx in range(3):
            channel = image[:, :, channel_idx]
            
            # Apply CLAHE to enhance contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(channel)
            
            # Multiple thresholds per channel
            for threshold in [60, 80, 100, 120, 140, 160, 180, 200]:
                _, thresh = cv2.threshold(enhanced, threshold, 255, cv2.THRESH_BINARY)
                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                all_contours.extend(contours)
        
        return all_contours
    
    def detect_cards(self, image: np.ndarray) -> List[CardCandidate]:
        """
        Detect cards using proven segmentation and characterization methods
        """
        logger.info("Starting proven card detection...")
        
        # Preprocess image
        image = self.preprocess_image(image)
        image_area = image.shape[0] * image.shape[1]
        
        # Get contours from multiple segmentation strategies
        logger.info("Running adaptive segmentation...")
        adaptive_contours = self.segment_image_adaptive(image)
        
        logger.info("Running RGB channel segmentation...")
        rgb_contours = self.segment_image_rgb_channels(image)
        
        # Combine all contours
        all_contours = adaptive_contours + rgb_contours
        logger.info(f"Found {len(all_contours)} total contours")
        
        # Characterize each contour
        card_characteristics = []
        for contour in all_contours:
            characteristics = self.characterize_card_contour(contour, image_area)
            if characteristics:
                card_characteristics.append(characteristics)
        
        logger.info(f"Found {len(card_characteristics)} potential card contours")
        
        # Sort by confidence
        card_characteristics.sort(key=lambda x: x['confidence'], reverse=True)
        
        # Convert to CardCandidate objects
        candidates = []
        for char in card_characteristics[:10]:  # Top 10 candidates
            try:
                # Get the card image using perspective transform
                card_image = self.extract_card_image(image, char['polygon'])
                if card_image is not None:
                    # Create polygon from the polygon points
                    polygon_points = char['polygon'].reshape(-1, 2)
                    polygon = Polygon(polygon_points)
                    
                    candidate = CardCandidate(card_image, polygon, char['confidence'])
                    candidates.append(candidate)
                    
                    logger.info(f"Card candidate: area_ratio={char['area_ratio']:.3f}, "
                              f"form_factor={char['form_factor']:.2f}, "
                              f"vertices={char['vertices']}, "
                              f"confidence={char['confidence']:.3f}")
            except Exception as e:
                logger.warning(f"Failed to create candidate: {e}")
                continue
        
        # Remove overlapping candidates
        unique_candidates = self.remove_overlapping_candidates(candidates)
        
        logger.info(f"Proven detection result: {len(unique_candidates)} unique candidates")
        return unique_candidates
    
    def preprocess_image(self, image: np.ndarray) -> np.ndarray:
        """Preprocess image for better detection"""
        # Resize if too large
        height, width = image.shape[:2]
        max_dimension = 1200
        
        if max(height, width) > max_dimension:
            scale_factor = max_dimension / max(height, width)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
        
        # Apply bilateral filter to reduce noise while preserving edges
        filtered = cv2.bilateralFilter(image, 9, 75, 75)
        
        # Enhance contrast using CLAHE in LAB color space
        lab = cv2.cvtColor(filtered, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        
        enhanced = cv2.merge([l, a, b])
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)
        
        return enhanced
    
    def extract_card_image(self, image: np.ndarray, polygon: np.ndarray) -> Optional[np.ndarray]:
        """Extract card image using perspective transform"""
        try:
            # Get the four corners of the polygon
            polygon_points = polygon.reshape(-1, 2).astype(np.float32)
            
            # If more than 4 points, find the convex hull and get 4 corners
            if len(polygon_points) > 4:
                hull = cv2.convexHull(polygon_points)
                hull_points = hull.reshape(-1, 2)
                
                # Get bounding rectangle and use its corners
                rect = cv2.minAreaRect(hull_points)
                box = cv2.boxPoints(rect)
                polygon_points = box.astype(np.float32)
            
            # Ensure we have exactly 4 points
            if len(polygon_points) != 4:
                return None
            
            # Order the points: top-left, top-right, bottom-right, bottom-left
            ordered_points = self.order_points(polygon_points)
            
            # Define the destination points (standard card aspect ratio)
            card_width = 400
            card_height = int(card_width * 1.4)  # Standard card ratio
            
            dst_points = np.array([
                [0, 0],
                [card_width - 1, 0],
                [card_width - 1, card_height - 1],
                [0, card_height - 1]
            ], dtype=np.float32)
            
            # Calculate perspective transform matrix
            transform_matrix = cv2.getPerspectiveTransform(ordered_points, dst_points)
            
            # Apply perspective transform
            card_image = cv2.warpPerspective(image, transform_matrix, (card_width, card_height))
            
            return card_image
            
        except Exception as e:
            logger.warning(f"Failed to extract card image: {e}")
            return None
    
    def order_points(self, points: np.ndarray) -> np.ndarray:
        """Order points in clockwise order starting from top-left"""
        # Initialize ordered points array
        ordered = np.zeros((4, 2), dtype=np.float32)
        
        # Sum and difference of coordinates
        s = points.sum(axis=1)
        diff = np.diff(points, axis=1)
        
        # Top-left point has smallest sum
        ordered[0] = points[np.argmin(s)]
        
        # Bottom-right point has largest sum
        ordered[2] = points[np.argmax(s)]
        
        # Top-right point has smallest difference
        ordered[1] = points[np.argmin(diff)]
        
        # Bottom-left point has largest difference
        ordered[3] = points[np.argmax(diff)]
        
        return ordered
    
    def remove_overlapping_candidates(self, candidates: List[CardCandidate], 
                                    overlap_threshold: float = 0.5) -> List[CardCandidate]:
        """Remove overlapping candidates, keeping the ones with higher confidence"""
        if len(candidates) <= 1:
            return candidates
        
        unique_candidates = []
        
        for candidate in candidates:
            is_duplicate = False
            
            for existing in unique_candidates:
                try:
                    intersection = candidate.polygon.intersection(existing.polygon)
                    intersection_area = intersection.area
                    
                    overlap_ratio = intersection_area / min(candidate.polygon.area, existing.polygon.area)
                    
                    if overlap_ratio > overlap_threshold:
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
    """Test the proven card detector"""
    import sys
    
    if len(sys.argv) != 2:
        print("Usage: python proven_card_detector.py <image_path>")
        return 1
    
    image_path = sys.argv[1]
    
    # Load image
    image = cv2.imread(image_path)
    if image is None:
        print(f"Error: Could not load image {image_path}")
        return 1
    
    print(f"🔍 Testing proven card detection on {image_path}...")
    
    # Test the detector
    detector = ProvenCardDetector()
    candidates = detector.detect_cards(image)
    
    print(f"✅ Found {len(candidates)} card candidates")
    
    # Save results
    for i, candidate in enumerate(candidates):
        output_path = f"proven_card_{i+1}.jpg"
        cv2.imwrite(output_path, candidate.image)
        print(f"   Card {i+1}: confidence={candidate.confidence:.3f}, saved to {output_path}")
    
    # Create visualization if we found cards
    if candidates:
        from card_detector import CardDetector
        temp_detector = CardDetector()
        viz_image = temp_detector.visualize_detection(image, candidates)
        cv2.imwrite("proven_detection_result.jpg", viz_image)
        print(f"   Visualization saved to: proven_detection_result.jpg")
    
    return 0

if __name__ == '__main__':
    exit(main())