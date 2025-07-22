#!/usr/bin/env python3
"""
Magic: The Gathering Card Database Scraper
Uses Scryfall API to build a comprehensive searchable database of all MTG cards with their different arts.
"""

import requests
import json
import sqlite3
import time
import argparse
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import logging
from pathlib import Path
import hashlib
from urllib.parse import urlparse

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("mtg_scraper.log"), logging.StreamHandler()],
)
logger = logging.getLogger(__name__)


class MTGCardScraper:
    """Main scraper class for MTG cards using Scryfall API"""

    def __init__(
        self,
        db_path: str = "mtg_complete.db",
        download_images: bool = False,
        force_rebuild: bool = False,
    ):
        self.db_path = db_path
        self.download_images = download_images
        self.force_rebuild = force_rebuild
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "MTG Card Database Scraper/1.0"})

        # Rate limiting (Scryfall allows 10 requests/second)
        self.last_request_time = 0
        self.min_request_interval = 0.1  # 100ms between requests

        # Image storage
        if download_images:
            self.image_dir = Path("card_images")
            self.image_dir.mkdir(exist_ok=True)

        self.init_database()

    def rate_limit(self):
        """Ensure we don't exceed Scryfall's rate limits"""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.min_request_interval:
            time.sleep(self.min_request_interval - time_since_last)
        self.last_request_time = time.time()

    def init_database(self):
        """Initialize SQLite database with optimized schema"""
        # Remove existing database if force rebuild is requested
        if self.force_rebuild and os.path.exists(self.db_path):
            logger.info(
                f"Force rebuild requested - removing existing database: {self.db_path}"
            )
            os.remove(self.db_path)
            logger.info("Existing database removed")

        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.execute("PRAGMA cache_size = 10000")

        # Main cards table
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS cards (
                id TEXT PRIMARY KEY,
                oracle_id TEXT,
                name TEXT NOT NULL,
                mana_cost TEXT,
                cmc REAL,
                type_line TEXT,
                oracle_text TEXT,
                power TEXT,
                toughness TEXT,
                loyalty TEXT,
                defense TEXT,
                colors TEXT,
                color_identity TEXT,
                keywords TEXT,
                legalities TEXT,
                reserved BOOLEAN,
                layout TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Card prints table (for different versions/arts)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS card_prints (
                id TEXT PRIMARY KEY,
                oracle_id TEXT,
                name TEXT NOT NULL,
                set_code TEXT,
                set_name TEXT,
                collector_number TEXT,
                rarity TEXT,
                artist TEXT,
                artist_ids TEXT,
                illustration_id TEXT,
                border_color TEXT,
                frame TEXT,
                frame_effects TEXT,
                full_art BOOLEAN,
                textless BOOLEAN,
                promo BOOLEAN,
                variation BOOLEAN,
                variation_of TEXT,
                digital BOOLEAN,
                released_at DATE,
                scryfall_uri TEXT,
                image_uris TEXT,
                prices TEXT,
                purchase_uris TEXT,
                related_uris TEXT,
                finishes TEXT,
                games TEXT,
                highres_image BOOLEAN,
                image_status TEXT,
                security_stamp TEXT,
                watermark TEXT,
                preview_info TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (oracle_id) REFERENCES cards (oracle_id)
            )
        """)

        # Card faces table (for multi-faced cards)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS card_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_id TEXT,
                face_name TEXT,
                mana_cost TEXT,
                cmc REAL,
                colors TEXT,
                type_line TEXT,
                oracle_text TEXT,
                power TEXT,
                toughness TEXT,
                loyalty TEXT,
                defense TEXT,
                artist TEXT,
                artist_id TEXT,
                illustration_id TEXT,
                image_uris TEXT,
                flavor_text TEXT,
                watermark TEXT,
                layout TEXT,
                FOREIGN KEY (card_id) REFERENCES card_prints (id)
            )
        """)

        # Indexes for performance
        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_cards_name ON cards (name)",
            "CREATE INDEX IF NOT EXISTS idx_cards_oracle_id ON cards (oracle_id)",
            "CREATE INDEX IF NOT EXISTS idx_cards_colors ON cards (colors)",
            "CREATE INDEX IF NOT EXISTS idx_cards_type_line ON cards (type_line)",
            "CREATE INDEX IF NOT EXISTS idx_prints_name ON card_prints (name)",
            "CREATE INDEX IF NOT EXISTS idx_prints_set ON card_prints (set_code)",
            "CREATE INDEX IF NOT EXISTS idx_prints_artist ON card_prints (artist)",
            "CREATE INDEX IF NOT EXISTS idx_prints_rarity ON card_prints (rarity)",
            "CREATE INDEX IF NOT EXISTS idx_prints_oracle_id ON card_prints (oracle_id)",
            "CREATE INDEX IF NOT EXISTS idx_faces_card_id ON card_faces (card_id)",
        ]

        for index in indexes:
            self.conn.execute(index)

        self.conn.commit()
        logger.info("Database initialized successfully")

    def get_bulk_data_urls(self) -> Dict[str, str]:
        """Get the latest bulk data download URLs"""
        self.rate_limit()
        response = self.session.get("https://api.scryfall.com/bulk-data")
        response.raise_for_status()

        bulk_data = response.json()
        urls = {}

        for item in bulk_data["data"]:
            if item["type"] == "all_cards":
                urls["all_cards"] = item["download_uri"]
            elif item["type"] == "unique_artwork":
                urls["unique_artwork"] = item["download_uri"]
            elif item["type"] == "default_cards":
                urls["default_cards"] = item["download_uri"]

        logger.info(f"Retrieved bulk data URLs: {list(urls.keys())}")
        return urls

    def download_bulk_data(self, url: str) -> List[Dict]:
        """Download and parse bulk data"""
        logger.info(f"Downloading bulk data from: {url}")

        response = self.session.get(url, stream=True)
        response.raise_for_status()

        # Parse JSON line by line to handle large files
        cards = []
        for line in response.iter_lines():
            if line:
                try:
                    card = json.loads(line.decode("utf-8"))
                    cards.append(card)
                except json.JSONDecodeError:
                    continue

        logger.info(f"Downloaded {len(cards)} cards from bulk data")
        return cards

    def process_card_data(self, card_data: Dict) -> Tuple[Dict, Dict, List[Dict]]:
        """Process card data into normalized format"""

        # Extract core card info
        card_info = {
            "id": card_data.get("oracle_id", card_data.get("id")),
            "oracle_id": card_data.get("oracle_id"),
            "name": card_data.get("name"),
            "mana_cost": card_data.get("mana_cost"),
            "cmc": card_data.get("cmc"),
            "type_line": card_data.get("type_line"),
            "oracle_text": card_data.get("oracle_text"),
            "power": card_data.get("power"),
            "toughness": card_data.get("toughness"),
            "loyalty": card_data.get("loyalty"),
            "defense": card_data.get("defense"),
            "colors": json.dumps(card_data.get("colors", [])),
            "color_identity": json.dumps(card_data.get("color_identity", [])),
            "keywords": json.dumps(card_data.get("keywords", [])),
            "legalities": json.dumps(card_data.get("legalities", {})),
            "reserved": card_data.get("reserved", False),
            "layout": card_data.get("layout"),
        }

        # Extract print info
        print_info = {
            "id": card_data.get("id"),
            "oracle_id": card_data.get("oracle_id"),
            "name": card_data.get("name"),
            "set_code": card_data.get("set"),
            "set_name": card_data.get("set_name"),
            "collector_number": card_data.get("collector_number"),
            "rarity": card_data.get("rarity"),
            "artist": card_data.get("artist"),
            "artist_ids": json.dumps(card_data.get("artist_ids", [])),
            "illustration_id": card_data.get("illustration_id"),
            "border_color": card_data.get("border_color"),
            "frame": card_data.get("frame"),
            "frame_effects": json.dumps(card_data.get("frame_effects", [])),
            "full_art": card_data.get("full_art", False),
            "textless": card_data.get("textless", False),
            "promo": card_data.get("promo", False),
            "variation": card_data.get("variation", False),
            "variation_of": card_data.get("variation_of"),
            "digital": card_data.get("digital", False),
            "released_at": card_data.get("released_at"),
            "scryfall_uri": card_data.get("scryfall_uri"),
            "image_uris": json.dumps(card_data.get("image_uris", {})),
            "prices": json.dumps(card_data.get("prices", {})),
            "purchase_uris": json.dumps(card_data.get("purchase_uris", {})),
            "related_uris": json.dumps(card_data.get("related_uris", {})),
            "finishes": json.dumps(card_data.get("finishes", [])),
            "games": json.dumps(card_data.get("games", [])),
            "highres_image": card_data.get("highres_image", False),
            "image_status": card_data.get("image_status"),
            "security_stamp": card_data.get("security_stamp"),
            "watermark": card_data.get("watermark"),
            "preview_info": json.dumps(card_data.get("preview", {})),
        }

        # Extract card faces (for multi-faced cards)
        faces = []
        if "card_faces" in card_data:
            for face in card_data["card_faces"]:
                face_info = {
                    "card_id": card_data.get("id"),
                    "face_name": face.get("name"),
                    "mana_cost": face.get("mana_cost"),
                    "cmc": face.get("cmc"),
                    "colors": json.dumps(face.get("colors", [])),
                    "type_line": face.get("type_line"),
                    "oracle_text": face.get("oracle_text"),
                    "power": face.get("power"),
                    "toughness": face.get("toughness"),
                    "loyalty": face.get("loyalty"),
                    "defense": face.get("defense"),
                    "artist": face.get("artist"),
                    "artist_id": face.get("artist_id"),
                    "illustration_id": face.get("illustration_id"),
                    "image_uris": json.dumps(face.get("image_uris", {})),
                    "flavor_text": face.get("flavor_text"),
                    "watermark": face.get("watermark"),
                    "layout": face.get("layout"),
                }
                faces.append(face_info)

        return card_info, print_info, faces

    def insert_card_data(self, card_info: Dict, print_info: Dict, faces: List[Dict]):
        """Insert card data into database"""

        # Insert or update card info
        self.conn.execute(
            """
            INSERT OR REPLACE INTO cards VALUES (
                :id, :oracle_id, :name, :mana_cost, :cmc, :type_line, :oracle_text,
                :power, :toughness, :loyalty, :defense, :colors, :color_identity,
                :keywords, :legalities, :reserved, :layout, 
                COALESCE((SELECT created_at FROM cards WHERE id = :id), CURRENT_TIMESTAMP),
                CURRENT_TIMESTAMP
            )
        """,
            card_info,
        )

        # Insert print info
        self.conn.execute(
            """
            INSERT OR REPLACE INTO card_prints VALUES (
                :id, :oracle_id, :name, :set_code, :set_name, :collector_number,
                :rarity, :artist, :artist_ids, :illustration_id, :border_color,
                :frame, :frame_effects, :full_art, :textless, :promo, :variation,
                :variation_of, :digital, :released_at, :scryfall_uri, :image_uris,
                :prices, :purchase_uris, :related_uris, :finishes, :games,
                :highres_image, :image_status, :security_stamp, :watermark,
                :preview_info, CURRENT_TIMESTAMP
            )
        """,
            print_info,
        )

        # Insert faces
        for face in faces:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO card_faces VALUES (
                    NULL, :card_id, :face_name, :mana_cost, :cmc, :colors,
                    :type_line, :oracle_text, :power, :toughness, :loyalty,
                    :defense, :artist, :artist_id, :illustration_id, :image_uris,
                    :flavor_text, :watermark, :layout
                )
            """,
                face,
            )

    def download_image(self, image_url: str, filename: str) -> bool:
        """Download card image"""
        if not self.download_images:
            return False

        try:
            self.rate_limit()
            response = self.session.get(image_url)
            response.raise_for_status()

            image_path = self.image_dir / filename
            with open(image_path, "wb") as f:
                f.write(response.content)

            return True
        except Exception as e:
            logger.error(f"Failed to download image {image_url}: {e}")
            return False

    def scrape_all_cards(self, use_bulk_data: bool = True):
        """Main scraping method"""
        logger.info("Starting MTG card scraping...")

        if use_bulk_data:
            # Use bulk data for efficiency
            urls = self.get_bulk_data_urls()

            # Download all cards data
            all_cards_url = urls.get("all_cards")
            if all_cards_url:
                cards = self.download_bulk_data(all_cards_url)
                self.process_bulk_cards(cards)
            else:
                logger.error("All cards bulk data URL not found")
        else:
            # Use search API for more control (slower)
            self.scrape_via_search_api()

    def process_bulk_cards(self, cards: List[Dict]):
        """Process cards from bulk data"""
        logger.info(f"Processing {len(cards)} cards...")

        batch_size = 1000
        processed = 0

        for i in range(0, len(cards), batch_size):
            batch = cards[i : i + batch_size]

            for card_data in batch:
                try:
                    card_info, print_info, faces = self.process_card_data(card_data)
                    self.insert_card_data(card_info, print_info, faces)

                    # Download images if enabled
                    if self.download_images and "image_uris" in card_data:
                        for size, url in card_data["image_uris"].items():
                            filename = f"{card_data['id']}_{size}.jpg"
                            self.download_image(url, filename)

                    processed += 1

                except Exception as e:
                    logger.error(
                        f"Error processing card {card_data.get('name', 'unknown')}: {e}"
                    )

            # Commit batch
            self.conn.commit()
            logger.info(f"Processed {processed}/{len(cards)} cards")

        logger.info("Bulk card processing completed")

    def scrape_via_search_api(self):
        """Alternative scraping method using search API"""
        logger.info("Starting search API scraping...")

        page = 1
        has_more = True

        while has_more:
            try:
                self.rate_limit()
                response = self.session.get(
                    f"https://api.scryfall.com/cards/search?q=*&page={page}&include_extras=true"
                )
                response.raise_for_status()

                data = response.json()
                cards = data.get("data", [])

                logger.info(f"Processing page {page} with {len(cards)} cards")

                for card_data in cards:
                    try:
                        card_info, print_info, faces = self.process_card_data(card_data)
                        self.insert_card_data(card_info, print_info, faces)
                    except Exception as e:
                        logger.error(
                            f"Error processing card {card_data.get('name', 'unknown')}: {e}"
                        )

                self.conn.commit()

                has_more = data.get("has_more", False)
                page += 1

            except Exception as e:
                logger.error(f"Error on page {page}: {e}")
                break

        logger.info("Search API scraping completed")

    def get_database_stats(self) -> Dict:
        """Get database statistics"""
        stats = {}

        # Count cards
        cursor = self.conn.execute("SELECT COUNT(*) FROM cards")
        stats["unique_cards"] = cursor.fetchone()[0]

        # Count prints
        cursor = self.conn.execute("SELECT COUNT(*) FROM card_prints")
        stats["total_prints"] = cursor.fetchone()[0]

        # Count faces
        cursor = self.conn.execute("SELECT COUNT(*) FROM card_faces")
        stats["card_faces"] = cursor.fetchone()[0]

        # Count by rarity
        cursor = self.conn.execute("""
            SELECT rarity, COUNT(*) 
            FROM card_prints 
            GROUP BY rarity
        """)
        stats["by_rarity"] = dict(cursor.fetchall())

        # Count by set
        cursor = self.conn.execute("""
            SELECT set_code, COUNT(*) 
            FROM card_prints 
            GROUP BY set_code 
            ORDER BY COUNT(*) DESC 
            LIMIT 10
        """)
        stats["top_sets"] = dict(cursor.fetchall())

        return stats

    def close(self):
        """Close database connection"""
        if hasattr(self, "conn"):
            self.conn.close()


def main():
    """Main execution function"""

    # Parse command line arguments
    parser = argparse.ArgumentParser(description="MTG Card Database Scraper")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Update the database with latest card data",
    )
    parser.add_argument(
        "--force-rebuild",
        action="store_true",
        help="Completely remove existing database and rebuild from scratch",
    )
    parser.add_argument(
        "--download-images",
        action="store_true",
        help="Download card images (increases database size significantly)",
    )
    parser.add_argument(
        "--db-path",
        default="mtg_complete.db",
        help="Path to the database file (default: mtg_complete.db)",
    )

    args = parser.parse_args()

    # Configuration
    DB_PATH = args.db_path
    DOWNLOAD_IMAGES = args.download_images
    FORCE_REBUILD = args.force_rebuild

    logger.info(f"Starting MTG database scraper")
    logger.info(f"Database path: {DB_PATH}")
    logger.info(f"Download images: {DOWNLOAD_IMAGES}")
    logger.info(f"Force rebuild: {FORCE_REBUILD}")

    # Initialize scraper
    scraper = MTGCardScraper(
        db_path=DB_PATH, download_images=DOWNLOAD_IMAGES, force_rebuild=FORCE_REBUILD
    )

    try:
        # Scrape all cards
        logger.info("Starting card scraping process...")
        scraper.scrape_all_cards(use_bulk_data=True)

        # Print statistics
        stats = scraper.get_database_stats()
        print("\n" + "=" * 50)
        print("DATABASE STATISTICS")
        print("=" * 50)
        print(f"Unique cards: {stats['unique_cards']:,}")
        print(f"Total prints: {stats['total_prints']:,}")
        print(f"Card faces: {stats['card_faces']:,}")
        print(f"\nBy rarity: {stats['by_rarity']}")
        print(f"\nTop 10 sets: {stats['top_sets']}")

        logger.info("Database scraping completed successfully!")

    except Exception as e:
        logger.error(f"Scraping failed: {e}")
        raise
    finally:
        scraper.close()


if __name__ == "__main__":
    main()
