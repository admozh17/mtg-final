#!/usr/bin/env python3
"""
MTG Card Scanner Matcher
Uses visual features to identify MTG cards from scanned images
"""

import sqlite3
import json
import cv2
import numpy as np
from PIL import Image
import imagehash
import requests
import logging
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
import os
from pathlib import Path
import pickle
import base64
from io import BytesIO
import threading
import time

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class MatchResult:
    """Result of card matching"""

    card_id: str
    name: str
    set_code: str
    collector_number: str
    confidence: float
    match_type: str  # 'exact', 'similar', 'partial'
    matched_features: List[str]
    image_url: Optional[str] = None


class MTGCardScanner:
    """Scanner system for MTG card identification"""

    def __init__(self, db_path: str = "mtg_complete.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

        # Thread lock for database operations
        self.db_lock = threading.Lock()

        # Initialize CV2 features
        self.orb = cv2.ORB_create(nfeatures=1000)
        self.sift = cv2.SIFT_create() if hasattr(cv2, "SIFT_create") else None
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)

        # Hash matching thresholds
        self.hash_thresholds = {
            "exact": 5,  # Very similar images
            "similar": 15,  # Similar images
            "partial": 25,  # Partially similar images
        }

        # Feature matching settings
        self.feature_match_threshold = 0.7
        self.min_match_count = 10

        # Initialize visual features cache
        self.features_cache = {}
        self.load_visual_features()

    def load_visual_features(self):
        """Load visual features from database into memory"""
        logger.info("Loading visual features from database...")

        with self.db_lock:
            cursor = self.conn.execute("""
                SELECT card_id, dhash_full, dhash_art, phash_full, phash_art,
                       corner_features, edge_features, keypoint_features,
                       image_full_path, image_normal_path
                FROM visual_features
                WHERE dhash_full IS NOT NULL
            """)

            for row in cursor.fetchall():
                card_id = row["card_id"]
                self.features_cache[card_id] = {
                    "dhash_full": row["dhash_full"],
                    "dhash_art": row["dhash_art"],
                    "phash_full": row["phash_full"],
                    "phash_art": row["phash_art"],
                    "corner_features": row["corner_features"],
                    "edge_features": row["edge_features"],
                    "keypoint_features": row["keypoint_features"],
                    "image_full_path": row["image_full_path"],
                    "image_normal_path": row["image_normal_path"],
                }

        logger.info(f"Loaded visual features for {len(self.features_cache)} cards")

    def extract_visual_features(self, image_path: str) -> Dict[str, Any]:
        """Extract comprehensive visual features from an image"""
        try:
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                logger.error(f"Could not load image: {image_path}")
                return {}

            # Convert to different formats
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))

            features = {}

            # Perceptual hashes
            features["dhash"] = str(imagehash.dhash(pil_image))
            features["phash"] = str(imagehash.phash(pil_image))
            features["ahash"] = str(imagehash.average_hash(pil_image))
            features["whash"] = str(imagehash.whash(pil_image))

            # Extract art region (approximate center crop)
            h, w = image.shape[:2]
            art_region = image[
                int(h * 0.1) : int(h * 0.7), int(w * 0.05) : int(w * 0.95)
            ]
            if art_region.size > 0:
                art_pil = Image.fromarray(cv2.cvtColor(art_region, cv2.COLOR_BGR2RGB))
                features["dhash_art"] = str(imagehash.dhash(art_pil))
                features["phash_art"] = str(imagehash.phash(art_pil))

            # Color analysis
            features["dominant_colors"] = self.extract_dominant_colors(image)
            features["color_histogram"] = self.extract_color_histogram(image)

            # Corner detection
            corners = cv2.goodFeaturesToTrack(
                gray, maxCorners=100, qualityLevel=0.01, minDistance=10
            )
            if corners is not None:
                features["corner_features"] = corners.tolist()

            # Edge detection
            edges = cv2.Canny(gray, 50, 150)
            features["edge_features"] = self.extract_edge_features(edges)

            # Keypoint detection (ORB)
            if self.orb:
                keypoints, descriptors = self.orb.detectAndCompute(gray, None)
                if descriptors is not None:
                    features["orb_keypoints"] = len(keypoints)
                    features["orb_descriptors"] = descriptors.tolist()

            # SIFT features (if available)
            if self.sift:
                keypoints, descriptors = self.sift.detectAndCompute(gray, None)
                if descriptors is not None:
                    features["sift_keypoints"] = len(keypoints)
                    features["sift_descriptors"] = descriptors.tolist()

            # Text regions (approximate locations)
            features["text_regions"] = self.detect_text_regions(image)

            # Set symbol detection
            features["set_symbol_region"] = self.detect_set_symbol_region(image)

            # Mana cost region
            features["mana_cost_region"] = self.detect_mana_cost_region(image)

            # Image dimensions and basic stats
            features["image_width"] = w
            features["image_height"] = h
            features["aspect_ratio"] = w / h
            features["brightness"] = np.mean(gray)
            features["contrast"] = np.std(gray)

            return features

        except Exception as e:
            logger.error(f"Error extracting features from {image_path}: {e}")
            return {}

    def extract_dominant_colors(self, image: np.ndarray, k: int = 5) -> List[List[int]]:
        """Extract dominant colors using K-means clustering"""
        try:
            # Reshape image to be a list of pixels
            pixels = image.reshape(-1, 3)
            pixels = np.float32(pixels)

            # Apply K-means clustering
            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
            _, labels, centers = cv2.kmeans(
                pixels, k, None, criteria, 10, cv2.KMEANS_RANDOM_CENTERS
            )

            # Convert centers to integers
            centers = np.uint8(centers)

            # Count pixels in each cluster
            unique_labels, counts = np.unique(labels, return_counts=True)

            # Sort by frequency
            sorted_indices = np.argsort(counts)[::-1]
            sorted_centers = centers[sorted_indices]

            return sorted_centers.tolist()

        except Exception as e:
            logger.error(f"Error extracting dominant colors: {e}")
            return []

    def extract_color_histogram(self, image: np.ndarray) -> List[float]:
        """Extract color histogram"""
        try:
            # Calculate histogram for each channel
            hist_b = cv2.calcHist([image], [0], None, [64], [0, 256])
            hist_g = cv2.calcHist([image], [1], None, [64], [0, 256])
            hist_r = cv2.calcHist([image], [2], None, [64], [0, 256])

            # Concatenate and normalize
            hist = np.concatenate([hist_b, hist_g, hist_r])
            hist = hist / (hist.sum() + 1e-7)  # Normalize

            return hist.flatten().tolist()

        except Exception as e:
            logger.error(f"Error extracting color histogram: {e}")
            return []

    def extract_edge_features(self, edges: np.ndarray) -> Dict[str, Any]:
        """Extract edge-based features"""
        try:
            # Find contours
            contours, _ = cv2.findContours(
                edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )

            if not contours:
                return {}

            # Analyze largest contour (likely card border)
            largest_contour = max(contours, key=cv2.contourArea)

            # Contour properties
            area = cv2.contourArea(largest_contour)
            perimeter = cv2.arcLength(largest_contour, True)

            # Approximate contour to polygon
            epsilon = 0.02 * perimeter
            approx = cv2.approxPolyDP(largest_contour, epsilon, True)

            # Bounding rectangle
            x, y, w, h = cv2.boundingRect(largest_contour)

            return {
                "contour_area": float(area),
                "contour_perimeter": float(perimeter),
                "contour_vertices": len(approx),
                "bounding_rect": [int(x), int(y), int(w), int(h)],
                "aspect_ratio": float(w) / float(h) if h > 0 else 0,
            }

        except Exception as e:
            logger.error(f"Error extracting edge features: {e}")
            return {}

    def detect_text_regions(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """Detect approximate text regions"""
        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

            # Use morphological operations to find text-like regions
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (20, 5))
            morph = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)

            # Find contours
            contours, _ = cv2.findContours(
                morph, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )

            text_regions = []
            for contour in contours:
                x, y, w, h = cv2.boundingRect(contour)

                # Filter by aspect ratio and size
                if 2 < w / h < 20 and w > 50 and h > 10:
                    text_regions.append(
                        {
                            "x": int(x),
                            "y": int(y),
                            "width": int(w),
                            "height": int(h),
                            "area": int(w * h),
                        }
                    )

            # Sort by area (larger regions first)
            text_regions.sort(key=lambda r: r["area"], reverse=True)

            return text_regions[:10]  # Return top 10 regions

        except Exception as e:
            logger.error(f"Error detecting text regions: {e}")
            return []

    def detect_set_symbol_region(self, image: np.ndarray) -> Optional[Dict[str, int]]:
        """Detect approximate set symbol region (bottom right area)"""
        try:
            h, w = image.shape[:2]

            # Set symbol is typically in the bottom right area
            # Approximate region based on typical card layout
            symbol_region = {
                "x": int(w * 0.7),
                "y": int(h * 0.8),
                "width": int(w * 0.25),
                "height": int(h * 0.15),
            }

            return symbol_region

        except Exception as e:
            logger.error(f"Error detecting set symbol region: {e}")
            return None

    def detect_mana_cost_region(self, image: np.ndarray) -> Optional[Dict[str, int]]:
        """Detect approximate mana cost region (top right area)"""
        try:
            h, w = image.shape[:2]

            # Mana cost is typically in the top right area
            mana_region = {
                "x": int(w * 0.65),
                "y": int(h * 0.05),
                "width": int(w * 0.3),
                "height": int(h * 0.15),
            }

            return mana_region

        except Exception as e:
            logger.error(f"Error detecting mana cost region: {e}")
            return None

    def save_visual_features(
        self, card_id: str, features: Dict[str, Any], image_path: str
    ):
        """Save visual features to database"""
        try:
            with self.db_lock:
                # Check if entry exists
                cursor = self.conn.execute(
                    "SELECT id FROM visual_features WHERE card_id = ?", (card_id,)
                )

                if cursor.fetchone():
                    # Update existing
                    self.conn.execute(
                        """
                        UPDATE visual_features SET
                            dhash_full = ?, dhash_art = ?, phash_full = ?, phash_art = ?,
                            whash_full = ?, whash_art = ?, ahash_full = ?, ahash_art = ?,
                            dominant_colors = ?, color_histogram = ?, average_color = ?,
                            corner_features = ?, edge_features = ?, keypoint_features = ?,
                            text_regions = ?, set_symbol_location = ?, mana_symbol_locations = ?,
                            image_full_path = ?, image_width = ?, image_height = ?,
                            processing_date = CURRENT_TIMESTAMP
                        WHERE card_id = ?
                    """,
                        (
                            features.get("dhash"),
                            features.get("dhash_art"),
                            features.get("phash"),
                            features.get("phash_art"),
                            features.get("whash"),
                            features.get("whash_art"),
                            features.get("ahash"),
                            features.get("ahash_art"),
                            json.dumps(features.get("dominant_colors", [])),
                            json.dumps(features.get("color_histogram", [])),
                            features.get("average_color"),
                            json.dumps(features.get("corner_features", [])),
                            json.dumps(features.get("edge_features", {})),
                            json.dumps(features.get("orb_descriptors", [])),
                            json.dumps(features.get("text_regions", [])),
                            json.dumps(features.get("set_symbol_region", {})),
                            json.dumps(features.get("mana_cost_region", {})),
                            image_path,
                            features.get("image_width"),
                            features.get("image_height"),
                            card_id,
                        ),
                    )
                else:
                    # Insert new
                    self.conn.execute(
                        """
                        INSERT INTO visual_features (
                            card_id, dhash_full, dhash_art, phash_full, phash_art,
                            whash_full, whash_art, ahash_full, ahash_art,
                            dominant_colors, color_histogram, average_color,
                            corner_features, edge_features, keypoint_features,
                            text_regions, set_symbol_location, mana_symbol_locations,
                            image_full_path, image_width, image_height
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (
                            card_id,
                            features.get("dhash"),
                            features.get("dhash_art"),
                            features.get("phash"),
                            features.get("phash_art"),
                            features.get("whash"),
                            features.get("whash_art"),
                            features.get("ahash"),
                            features.get("ahash_art"),
                            json.dumps(features.get("dominant_colors", [])),
                            json.dumps(features.get("color_histogram", [])),
                            features.get("average_color"),
                            json.dumps(features.get("corner_features", [])),
                            json.dumps(features.get("edge_features", {})),
                            json.dumps(features.get("orb_descriptors", [])),
                            json.dumps(features.get("text_regions", [])),
                            json.dumps(features.get("set_symbol_region", {})),
                            json.dumps(features.get("mana_cost_region", {})),
                            image_path,
                            features.get("image_width"),
                            features.get("image_height"),
                        ),
                    )

                self.conn.commit()

                # Update cache
                self.features_cache[card_id] = {
                    "dhash_full": features.get("dhash"),
                    "dhash_art": features.get("dhash_art"),
                    "phash_full": features.get("phash"),
                    "phash_art": features.get("phash_art"),
                    "corner_features": json.dumps(features.get("corner_features", [])),
                    "edge_features": json.dumps(features.get("edge_features", {})),
                    "keypoint_features": json.dumps(
                        features.get("orb_descriptors", [])
                    ),
                    "image_full_path": image_path,
                    "image_normal_path": image_path,
                }

        except Exception as e:
            logger.error(f"Error saving visual features for {card_id}: {e}")

    def calculate_hash_distance(self, hash1: str, hash2: str) -> int:
        """Calculate Hamming distance between two hashes"""
        try:
            return imagehash.hex_to_hash(hash1) - imagehash.hex_to_hash(hash2)
        except Exception:
            return 999  # Max distance for invalid hashes

    def match_by_hash(
        self, query_features: Dict[str, Any], max_results: int = 10
    ) -> List[MatchResult]:
        """Match cards using perceptual hashes"""
        matches = []

        query_dhash = query_features.get("dhash")
        query_phash = query_features.get("phash")
        query_dhash_art = query_features.get("dhash_art")
        query_phash_art = query_features.get("phash_art")

        if not any([query_dhash, query_phash, query_dhash_art, query_phash_art]):
            return matches

        # Get card info for results
        with self.db_lock:
            cursor = self.conn.execute(
                """
                SELECT id, name, set_code, collector_number, image_uris
                FROM cards
                WHERE id IN ({})
            """.format(",".join(["?" for _ in self.features_cache.keys()])),
                list(self.features_cache.keys()),
            )

            card_info = {row["id"]: row for row in cursor.fetchall()}

        # Calculate distances for all cached cards
        for card_id, features in self.features_cache.items():
            if card_id not in card_info:
                continue

            card_data = card_info[card_id]
            distances = []
            matched_features = []

            # Compare full image hashes
            if query_dhash and features.get("dhash_full"):
                dist = self.calculate_hash_distance(query_dhash, features["dhash_full"])
                distances.append(dist)
                matched_features.append(f"dhash_full:{dist}")

            if query_phash and features.get("phash_full"):
                dist = self.calculate_hash_distance(query_phash, features["phash_full"])
                distances.append(dist)
                matched_features.append(f"phash_full:{dist}")

            # Compare art region hashes
            if query_dhash_art and features.get("dhash_art"):
                dist = self.calculate_hash_distance(
                    query_dhash_art, features["dhash_art"]
                )
                distances.append(dist)
                matched_features.append(f"dhash_art:{dist}")

            if query_phash_art and features.get("phash_art"):
                dist = self.calculate_hash_distance(
                    query_phash_art, features["phash_art"]
                )
                distances.append(dist)
                matched_features.append(f"phash_art:{dist}")

            if not distances:
                continue

            # Use minimum distance as overall score
            min_distance = min(distances)

            # Determine match type and confidence
            if min_distance <= self.hash_thresholds["exact"]:
                match_type = "exact"
                confidence = 1.0 - (min_distance / self.hash_thresholds["exact"])
            elif min_distance <= self.hash_thresholds["similar"]:
                match_type = "similar"
                confidence = 1.0 - (min_distance / self.hash_thresholds["similar"])
            elif min_distance <= self.hash_thresholds["partial"]:
                match_type = "partial"
                confidence = 1.0 - (min_distance / self.hash_thresholds["partial"])
            else:
                continue  # Skip low-confidence matches

            # Get image URL
            image_uris = (
                json.loads(card_data["image_uris"]) if card_data["image_uris"] else {}
            )
            image_url = image_uris.get("normal") or image_uris.get("large")

            matches.append(
                MatchResult(
                    card_id=card_id,
                    name=card_data["name"],
                    set_code=card_data["set_code"] or "",
                    collector_number=card_data["collector_number"] or "",
                    confidence=confidence,
                    match_type=match_type,
                    matched_features=matched_features,
                    image_url=image_url,
                )
            )

        # Sort by confidence and return top results
        matches.sort(key=lambda x: x.confidence, reverse=True)
        return matches[:max_results]

    def match_by_features(
        self, query_features: Dict[str, Any], max_results: int = 10
    ) -> List[MatchResult]:
        """Match cards using advanced features like keypoints"""
        matches = []

        query_descriptors = query_features.get("orb_descriptors")
        if not query_descriptors:
            return matches

        query_descriptors = np.array(query_descriptors, dtype=np.uint8)

        # Get card info for results
        with self.db_lock:
            cursor = self.conn.execute(
                """
                SELECT id, name, set_code, collector_number, image_uris
                FROM cards
                WHERE id IN ({})
            """.format(",".join(["?" for _ in self.features_cache.keys()])),
                list(self.features_cache.keys()),
            )

            card_info = {row["id"]: row for row in cursor.fetchall()}

        # Match against all cached features
        for card_id, features in self.features_cache.items():
            if card_id not in card_info:
                continue

            try:
                # Get stored descriptors
                stored_descriptors = features.get("keypoint_features")
                if not stored_descriptors:
                    continue

                stored_descriptors = json.loads(stored_descriptors)
                if not stored_descriptors:
                    continue

                stored_descriptors = np.array(stored_descriptors, dtype=np.uint8)

                # Match descriptors
                matches_kp = self.matcher.match(query_descriptors, stored_descriptors)

                # Filter good matches
                good_matches = [m for m in matches_kp if m.distance < 50]

                if len(good_matches) < self.min_match_count:
                    continue

                # Calculate confidence based on number of good matches
                confidence = min(len(good_matches) / 100.0, 1.0)

                # Get image URL
                card_data = card_info[card_id]
                image_uris = (
                    json.loads(card_data["image_uris"])
                    if card_data["image_uris"]
                    else {}
                )
                image_url = image_uris.get("normal") or image_uris.get("large")

                matches.append(
                    MatchResult(
                        card_id=card_id,
                        name=card_data["name"],
                        set_code=card_data["set_code"] or "",
                        collector_number=card_data["collector_number"] or "",
                        confidence=confidence,
                        match_type="feature",
                        matched_features=[f"keypoints:{len(good_matches)}"],
                        image_url=image_url,
                    )
                )

            except Exception as e:
                logger.error(f"Error matching features for {card_id}: {e}")
                continue

        # Sort by confidence and return top results
        matches.sort(key=lambda x: x.confidence, reverse=True)
        return matches[:max_results]

    def scan_card(self, image_path: str, max_results: int = 10) -> List[MatchResult]:
        """Scan a card image and return matches"""
        logger.info(f"Scanning card: {image_path}")

        # Extract features from query image
        query_features = self.extract_visual_features(image_path)
        if not query_features:
            logger.error("Failed to extract features from query image")
            return []

        # Try different matching methods
        all_matches = []

        # Hash-based matching (fastest, most reliable)
        hash_matches = self.match_by_hash(query_features, max_results)
        all_matches.extend(hash_matches)

        # Feature-based matching (slower, more detailed)
        feature_matches = self.match_by_features(query_features, max_results)
        all_matches.extend(feature_matches)

        # Combine and deduplicate results
        seen_cards = set()
        final_matches = []

        for match in all_matches:
            if match.card_id not in seen_cards:
                seen_cards.add(match.card_id)
                final_matches.append(match)

        # Sort by confidence
        final_matches.sort(key=lambda x: x.confidence, reverse=True)

        logger.info(f"Found {len(final_matches)} matches")
        return final_matches[:max_results]

    def scan_card_from_url(
        self, image_url: str, max_results: int = 10
    ) -> List[MatchResult]:
        """Scan a card from an image URL"""
        try:
            # Download image
            response = requests.get(image_url)
            response.raise_for_status()

            # Save temporarily
            temp_path = "temp_scan_image.jpg"
            with open(temp_path, "wb") as f:
                f.write(response.content)

            # Scan
            results = self.scan_card(temp_path, max_results)

            # Clean up
            if os.path.exists(temp_path):
                os.remove(temp_path)

            return results

        except Exception as e:
            logger.error(f"Error scanning card from URL {image_url}: {e}")
            return []

    def preprocess_database_images(self, limit: int = None):
        """Preprocess images from database to extract visual features"""
        logger.info("Preprocessing database images...")

        with self.db_lock:
            query = """
                SELECT c.id, c.name, c.image_uris, c.set_code, c.collector_number
                FROM cards c
                LEFT JOIN visual_features vf ON c.id = vf.card_id
                WHERE c.image_uris IS NOT NULL 
                  AND vf.card_id IS NULL
            """

            if limit:
                query += f" LIMIT {limit}"

            cursor = self.conn.execute(query)
            cards_to_process = cursor.fetchall()

        logger.info(f"Found {len(cards_to_process)} cards to process")

        processed = 0
        for card in cards_to_process:
            try:
                card_id = card["id"]
                image_uris = (
                    json.loads(card["image_uris"]) if card["image_uris"] else {}
                )

                # Get image URL (prefer normal size)
                image_url = image_uris.get("normal") or image_uris.get("large")
                if not image_url:
                    continue

                # Download image
                response = requests.get(image_url)
                response.raise_for_status()

                # Save temporarily
                temp_path = f"temp_process_{card_id}.jpg"
                with open(temp_path, "wb") as f:
                    f.write(response.content)

                # Extract features
                features = self.extract_visual_features(temp_path)
                if features:
                    self.save_visual_features(card_id, features, temp_path)
                    processed += 1

                    if processed % 100 == 0:
                        logger.info(
                            f"Processed {processed}/{len(cards_to_process)} cards"
                        )

                # Clean up
                if os.path.exists(temp_path):
                    os.remove(temp_path)

                # Small delay to be respectful
                time.sleep(0.1)

            except Exception as e:
                logger.error(
                    f"Error processing card {card.get('name', 'unknown')}: {e}"
                )
                continue

        logger.info(f"Preprocessing complete. Processed {processed} cards")

    def close(self):
        """Close database connection"""
        if hasattr(self, "conn"):
            self.conn.close()


class MTGScannerAPI:
    """API wrapper for the scanner system"""

    def __init__(self, db_path: str = "mtg_complete.db"):
        self.scanner = MTGCardScanner(db_path)

    def scan_image_file(self, file_path: str, max_results: int = 10) -> Dict[str, Any]:
        """Scan an image file and return JSON results"""
        try:
            matches = self.scanner.scan_card(file_path, max_results)

            return {
                "success": True,
                "matches_found": len(matches),
                "matches": [
                    {
                        "card_id": match.card_id,
                        "name": match.name,
                        "set_code": match.set_code,
                        "collector_number": match.collector_number,
                        "confidence": match.confidence,
                        "match_type": match.match_type,
                        "matched_features": match.matched_features,
                        "image_url": match.image_url,
                    }
                    for match in matches
                ],
            }

        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "matches_found": 0,
                "matches": [],
            }

    def scan_image_url(self, image_url: str, max_results: int = 10) -> Dict[str, Any]:
        """Scan an image from URL and return JSON results"""
        try:
            matches = self.scanner.scan_card_from_url(image_url, max_results)

            return {
                "success": True,
                "matches_found": len(matches),
                "matches": [
                    {
                        "card_id": match.card_id,
                        "name": match.name,
                        "set_code": match.set_code,
                        "collector_number": match.collector_number,
                        "confidence": match.confidence,
                        "match_type": match.match_type,
                        "matched_features": match.matched_features,
                        "image_url": match.image_url,
                    }
                    for match in matches
                ],
            }

        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "matches_found": 0,
                "matches": [],
            }

    def scan_base64_image(
        self, base64_data: str, max_results: int = 10
    ) -> Dict[str, Any]:
        """Scan a base64-encoded image and return JSON results"""
        try:
            # Decode base64 image
            image_data = base64.b64decode(base64_data)

            # Save temporarily
            temp_path = "temp_base64_scan.jpg"
            with open(temp_path, "wb") as f:
                f.write(image_data)

            # Scan
            result = self.scan_image_file(temp_path, max_results)

            # Clean up
            if os.path.exists(temp_path):
                os.remove(temp_path)

            return result

        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "matches_found": 0,
                "matches": [],
            }

    def preprocess_images(self, limit: int = None) -> Dict[str, Any]:
        """Preprocess database images for better matching"""
        try:
            self.scanner.preprocess_database_images(limit)

            return {
                "success": True,
                "message": f"Preprocessing completed for {limit or 'all'} images",
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    def search_by_name(self, card_name: str, max_results: int = 10) -> Dict[str, Any]:
        """Search for cards by name in the database"""
        try:
            with self.scanner.db_lock:
                # Search for cards by name (fuzzy search)
                cursor = self.scanner.conn.execute(
                    """
                    SELECT 
                        cp.id,
                        cp.name,
                        cp.set_code,
                        cp.set_name,
                        cp.collector_number,
                        cp.image_uris,
                        c.type_line,
                        c.mana_cost,
                        c.oracle_text,
                        c.colors,
                        c.cmc
                    FROM card_prints cp
                    JOIN cards c ON cp.oracle_id = c.oracle_id
                    WHERE cp.name LIKE ? OR c.name LIKE ?
                    ORDER BY 
                        CASE 
                            WHEN cp.name = ? THEN 1
                            WHEN cp.name LIKE ? THEN 2
                            ELSE 3
                        END,
                        cp.name
                    LIMIT ?
                """,
                    (
                        f"%{card_name}%",
                        f"%{card_name}%",
                        card_name,
                        f"{card_name}%",
                        max_results,
                    ),
                )

                matches = []
                for row in cursor.fetchall():
                    # Parse image URIs
                    image_uris = (
                        json.loads(row["image_uris"]) if row["image_uris"] else {}
                    )

                    matches.append(
                        {
                            "card_id": row["id"],
                            "name": row["name"],
                            "set_code": row["set_code"],
                            "set_name": row["set_name"],
                            "collector_number": row["collector_number"],
                            "type_line": row["type_line"],
                            "mana_cost": row["mana_cost"],
                            "oracle_text": row["oracle_text"],
                            "colors": row["colors"],
                            "cmc": row["cmc"],
                            "image_url": image_uris.get("normal", ""),
                            "image_uris": image_uris,
                        }
                    )

                return {
                    "success": True,
                    "matches_found": len(matches),
                    "matches": matches,
                }

        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "matches_found": 0,
                "matches": [],
            }

    def get_stats(self) -> Dict[str, Any]:
        """Get scanner statistics"""
        try:
            with self.scanner.db_lock:
                # Count total cards
                cursor = self.scanner.conn.execute("SELECT COUNT(*) FROM cards")
                total_cards = cursor.fetchone()[0]

                # Count processed cards
                cursor = self.scanner.conn.execute(
                    "SELECT COUNT(*) FROM visual_features"
                )
                processed_cards = cursor.fetchone()[0]

                # Count by match type capabilities
                cursor = self.scanner.conn.execute("""
                    SELECT 
                        COUNT(CASE WHEN dhash_full IS NOT NULL THEN 1 END) as hash_ready,
                        COUNT(CASE WHEN keypoint_features IS NOT NULL THEN 1 END) as feature_ready,
                        COUNT(CASE WHEN dominant_colors IS NOT NULL THEN 1 END) as color_ready
                    FROM visual_features
                """)

                capabilities = cursor.fetchone()

                return {
                    "success": True,
                    "total_cards": total_cards,
                    "processed_cards": processed_cards,
                    "processing_percentage": (processed_cards / total_cards * 100)
                    if total_cards > 0
                    else 0,
                    "capabilities": {
                        "hash_matching": capabilities[0] if capabilities else 0,
                        "feature_matching": capabilities[1] if capabilities else 0,
                        "color_matching": capabilities[2] if capabilities else 0,
                    },
                }

        except Exception as e:
            return {"success": False, "error": str(e)}

    def close(self):
        """Close scanner"""
        self.scanner.close()


def main():
    """Command-line interface for card scanning"""
    import argparse

    parser = argparse.ArgumentParser(description="MTG Card Scanner")
    parser.add_argument("--db", default="mtg_complete.db", help="Database path")
    parser.add_argument("--scan", help="Scan an image file")
    parser.add_argument("--scan-url", help="Scan an image from URL")
    parser.add_argument(
        "--preprocess", type=int, help="Preprocess N images from database"
    )
    parser.add_argument(
        "--preprocess-all", action="store_true", help="Preprocess all images"
    )
    parser.add_argument("--stats", action="store_true", help="Show scanner statistics")
    parser.add_argument(
        "--max-results", type=int, default=10, help="Maximum results to return"
    )

    args = parser.parse_args()

    # Initialize scanner API
    scanner_api = MTGScannerAPI(args.db)

    try:
        if args.scan:
            # Scan image file
            result = scanner_api.scan_image_file(args.scan, args.max_results)

            if result["success"]:
                print(f"Found {result['matches_found']} matches:")
                for i, match in enumerate(result["matches"], 1):
                    print(
                        f"\n{i}. {match['name']} [{match['set_code']}] #{match['collector_number']}"
                    )
                    print(f"   Confidence: {match['confidence']:.2%}")
                    print(f"   Match Type: {match['match_type']}")
                    print(f"   Features: {', '.join(match['matched_features'])}")
                    if match["image_url"]:
                        print(f"   Image: {match['image_url']}")
            else:
                print(f"Scan failed: {result['error']}")

        elif args.scan_url:
            # Scan image URL
            result = scanner_api.scan_image_url(args.scan_url, args.max_results)

            if result["success"]:
                print(f"Found {result['matches_found']} matches:")
                for i, match in enumerate(result["matches"], 1):
                    print(
                        f"\n{i}. {match['name']} [{match['set_code']}] #{match['collector_number']}"
                    )
                    print(f"   Confidence: {match['confidence']:.2%}")
                    print(f"   Match Type: {match['match_type']}")
                    print(f"   Features: {', '.join(match['matched_features'])}")
            else:
                print(f"Scan failed: {result['error']}")

        elif args.preprocess is not None:
            # Preprocess images
            print(f"Preprocessing {args.preprocess} images...")
            result = scanner_api.preprocess_images(args.preprocess)

            if result["success"]:
                print(result["message"])
            else:
                print(f"Preprocessing failed: {result['error']}")

        elif args.preprocess_all:
            # Preprocess all images
            print("Preprocessing all images...")
            result = scanner_api.preprocess_images(None)

            if result["success"]:
                print(result["message"])
            else:
                print(f"Preprocessing failed: {result['error']}")

        elif args.stats:
            # Show statistics
            result = scanner_api.get_stats()

            if result["success"]:
                print("Scanner Statistics:")
                print(f"  Total cards: {result['total_cards']:,}")
                print(f"  Processed cards: {result['processed_cards']:,}")
                print(f"  Processing: {result['processing_percentage']:.1f}%")
                print(
                    f"  Hash matching ready: {result['capabilities']['hash_matching']:,}"
                )
                print(
                    f"  Feature matching ready: {result['capabilities']['feature_matching']:,}"
                )
                print(
                    f"  Color matching ready: {result['capabilities']['color_matching']:,}"
                )
            else:
                print(f"Stats failed: {result['error']}")

        else:
            # Interactive mode
            print("MTG Card Scanner - Interactive Mode")
            print("Commands:")
            print("  scan <file_path> - Scan an image file")
            print("  url <image_url> - Scan an image from URL")
            print("  preprocess <N> - Preprocess N images")
            print("  stats - Show statistics")
            print("  quit - Exit")
            print()

            while True:
                try:
                    command = input("Scanner> ").strip().split()

                    if not command:
                        continue

                    if command[0] == "quit":
                        break

                    elif command[0] == "scan" and len(command) > 1:
                        result = scanner_api.scan_image_file(
                            command[1], args.max_results
                        )

                        if result["success"]:
                            print(f"Found {result['matches_found']} matches:")
                            for i, match in enumerate(result["matches"], 1):
                                print(
                                    f"{i}. {match['name']} [{match['set_code']}] - {match['confidence']:.2%}"
                                )
                        else:
                            print(f"Scan failed: {result['error']}")

                    elif command[0] == "url" and len(command) > 1:
                        result = scanner_api.scan_image_url(
                            command[1], args.max_results
                        )

                        if result["success"]:
                            print(f"Found {result['matches_found']} matches:")
                            for i, match in enumerate(result["matches"], 1):
                                print(
                                    f"{i}. {match['name']} [{match['set_code']}] - {match['confidence']:.2%}"
                                )
                        else:
                            print(f"Scan failed: {result['error']}")

                    elif command[0] == "preprocess" and len(command) > 1:
                        try:
                            limit = int(command[1])
                            print(f"Preprocessing {limit} images...")
                            result = scanner_api.preprocess_images(limit)

                            if result["success"]:
                                print(result["message"])
                            else:
                                print(f"Preprocessing failed: {result['error']}")
                        except ValueError:
                            print("Invalid number for preprocessing")

                    elif command[0] == "stats":
                        result = scanner_api.get_stats()

                        if result["success"]:
                            print(
                                f"Processed: {result['processed_cards']:,}/{result['total_cards']:,} ({result['processing_percentage']:.1f}%)"
                            )
                        else:
                            print(f"Stats failed: {result['error']}")

                    else:
                        print("Unknown command or missing arguments")

                    print()

                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"Error: {e}")

    finally:
        scanner_api.close()


if __name__ == "__main__":
    main()
