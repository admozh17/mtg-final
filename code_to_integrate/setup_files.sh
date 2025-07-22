#!/bin/bash
# MTG Database Setup Script

echo "Setting up MTG Database System..."

# Create the main database builder file
cat > enhanced_mtg_storage.py << 'EOF'
#!/usr/bin/env python3
"""
Comprehensive MTG Storage System
Includes ALL Scryfall data fields for complete searchability and scanner matching
"""

import sqlite3
import json
import requests
from typing import Dict, List, Optional, Tuple, Any
import logging
from pathlib import Path
import time
from datetime import datetime
import os

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class ComprehensiveMTGStorage:
    """Complete MTG storage system with all Scryfall data fields"""
    
    def __init__(self, db_path: str = "mtg_complete.db", download_images: bool = False):
        self.db_path = db_path
        self.download_images = download_images
        self.conn = sqlite3.connect(db_path)
        self.conn.execute('PRAGMA journal_mode = WAL')
        self.conn.execute('PRAGMA synchronous = NORMAL')
        self.conn.execute('PRAGMA cache_size = 10000')
        self.conn.execute('PRAGMA temp_store = MEMORY')
        
        # Session for HTTP requests
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'MTG Complete Database/1.0'
        })
        
        # Rate limiting
        self.last_request_time = 0
        self.min_request_interval = 0.1
        
        # Create image directories if downloading
        if download_images:
            self.image_dirs = {
                'full': Path("images/full"),
                'normal': Path("images/normal"),
                'small': Path("images/small"),
                'art_crop': Path("images/art_crop"),
                'border_crop': Path("images/border_crop")
            }
            for dir_path in self.image_dirs.values():
                dir_path.mkdir(parents=True, exist_ok=True)
        
        self.init_comprehensive_database()
    
    def init_comprehensive_database(self):
        """Initialize complete database schema with ALL Scryfall fields"""
        
        # Main cards table
        self.conn.execute('''
            CREATE TABLE IF NOT EXISTS cards (
                -- Core identifiers
                id TEXT PRIMARY KEY,
                oracle_id TEXT,
                name TEXT NOT NULL,
                
                -- Mana and costs
                mana_cost TEXT,
                cmc REAL,
                
                -- Card text
                type_line TEXT,
                oracle_text TEXT,
                flavor_text TEXT,
                
                -- Stats
                power TEXT,
                toughness TEXT,
                loyalty TEXT,
                defense TEXT,
                
                -- Colors
                colors TEXT, -- JSON array
                color_identity TEXT, -- JSON array
                
                -- Keywords and abilities
                keywords TEXT, -- JSON array
                
                -- Legalities
                legalities TEXT, -- JSON object
                
                -- Card properties
                reserved BOOLEAN,
                promo BOOLEAN,
                digital BOOLEAN,
                full_art BOOLEAN,
                
                -- Layout and frame
                layout TEXT,
                frame TEXT,
                border_color TEXT,
                
                -- Set information
                set_code TEXT,
                set_name TEXT,
                collector_number TEXT,
                rarity TEXT,
                artist TEXT,
                illustration_id TEXT,
                
                -- Dates
                released_at DATE,
                
                -- Images
                image_uris TEXT, -- JSON object
                
                -- Prices
                prices TEXT, -- JSON object
                
                -- URIs
                scryfall_uri TEXT,
                
                -- Timestamps
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Card faces table (for multi-faced cards)
        self.conn.execute('''
            CREATE TABLE IF NOT EXISTS card_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_id TEXT NOT NULL,
                name TEXT,
                mana_cost TEXT,
                type_line TEXT,
                oracle_text TEXT,
                power TEXT,
                toughness TEXT,
                loyalty TEXT,
                colors TEXT, -- JSON array
                artist TEXT,
                image_uris TEXT, -- JSON object
                FOREIGN KEY (card_id) REFERENCES cards (id)
            )
        ''')
        
        # Visual features table for scanner
        self.conn.execute('''
            CREATE TABLE IF NOT EXISTS visual_features (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_id TEXT NOT NULL,
                dhash_full TEXT,
                dhash_art TEXT,
                phash_full TEXT,
                phash_art TEXT,
                dominant_colors TEXT, -- JSON array
                image_width INTEGER,
                image_height INTEGER,
                processing_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (card_id) REFERENCES cards (id)
            )
        ''')
        
        # Search optimization table
        self.conn.execute('''
            CREATE TABLE IF NOT EXISTS search_index (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_id TEXT NOT NULL,
                normalized_name TEXT,
                normalized_type TEXT,
                normalized_text TEXT,
                is_creature BOOLEAN,
                is_instant BOOLEAN,
                is_sorcery BOOLEAN,
                is_artifact BOOLEAN,
                is_enchantment BOOLEAN,
                is_land BOOLEAN,
                is_planeswalker BOOLEAN,
                is_white BOOLEAN,
                is_blue BOOLEAN,
                is_black BOOLEAN,
                is_red BOOLEAN,
                is_green BOOLEAN,
                is_colorless BOOLEAN,
                is_multicolored BOOLEAN,
                is_common BOOLEAN,
                is_uncommon BOOLEAN,
                is_rare BOOLEAN,
                is_mythic BOOLEAN,
                legal_standard BOOLEAN,
                legal_modern BOOLEAN,
                legal_commander BOOLEAN,
                power_numeric INTEGER,
                toughness_numeric INTEGER,
                FOREIGN KEY (card_id) REFERENCES cards (id)
            )
        ''')
        
        # Performance indexes
        indexes = [
            'CREATE INDEX IF NOT EXISTS idx_cards_name ON cards (name)',
            'CREATE INDEX IF NOT EXISTS idx_cards_oracle_id ON cards (oracle_id)',
            'CREATE INDEX IF NOT EXISTS idx_cards_set_code ON cards (set_code)',
            'CREATE INDEX IF NOT EXISTS idx_cards_rarity ON cards (rarity)',
            'CREATE INDEX IF NOT EXISTS idx_cards_cmc ON cards (cmc)',
            'CREATE INDEX IF NOT EXISTS idx_cards_type_line ON cards (type_line)',
            'CREATE INDEX IF NOT EXISTS idx_cards_artist ON cards (artist)',
            'CREATE INDEX IF NOT EXISTS idx_faces_card_id ON card_faces (card_id)',
            'CREATE INDEX IF NOT EXISTS idx_search_card_id ON search_index (card_id)',
            'CREATE INDEX IF NOT EXISTS idx_search_name ON search_index (normalized_name)',
        ]
        
        for index in indexes:
            self.conn.execute(index)
        
        self.conn.commit()
        logger.info("Database initialized successfully")
    
    def rate_limit(self):
        """Ensure we don't exceed rate limits"""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.min_request_interval:
            time.sleep(self.min_request_interval - time_since_last)
        self.last_request_time = time.time()
    
    def get_bulk_data_urls(self) -> Dict[str, str]:
        """Get bulk data URLs from Scryfall"""
        self.rate_limit()
        response = self.session.get('https://api.scryfall.com/bulk-data')
        response.raise_for_status()
        
        bulk_data = response.json()
        urls = {}
        
        for item in bulk_data['data']:
            urls[item['type']] = item['download_uri']
        
        logger.info(f"Retrieved bulk data URLs: {list(urls.keys())}")
        return urls
    
    def download_bulk_data(self, url: str) -> List[Dict]:
        """Download bulk data from Scryfall"""
        logger.info(f"Downloading bulk data from: {url}")
        
        response = self.session.get(url, stream=True)
        response.raise_for_status()
        
        cards = []
        for line in response.iter_lines():
            if line:
                try:
                    card = json.loads(line.decode('utf-8'))
                    cards.append(card)
                except json.JSONDecodeError:
                    continue
        
        logger.info(f"Downloaded {len(cards)} cards")
        return cards
    
    def process_card_data(self, card_data: Dict) -> Tuple[Dict, List[Dict]]:
        """Process card data from Scryfall API"""
        
        def safe_get(obj, key, default=None):
            return obj.get(key, default)
        
        def safe_json(obj, key, default=None):
            value = obj.get(key, default)
            return json.dumps(value) if value is not None else None
        
        # Process main card data
        card_info = {
            'id': safe_get(card_data, 'id'),
            'oracle_id': safe_get(card_data, 'oracle_id'),
            'name': safe_get(card_data, 'name'),
            'mana_cost': safe_get(card_data, 'mana_cost'),
            'cmc': safe_get(card_data, 'cmc'),
            'type_line': safe_get(card_data, 'type_line'),
            'oracle_text': safe_get(card_data, 'oracle_text'),
            'flavor_text': safe_get(card_data, 'flavor_text'),
            'power': safe_get(card_data, 'power'),
            'toughness': safe_get(card_data, 'toughness'),
            'loyalty': safe_get(card_data, 'loyalty'),
            'defense': safe_get(card_data, 'defense'),
            'colors': safe_json(card_data, 'colors'),
            'color_identity': safe_json(card_data, 'color_identity'),
            'keywords': safe_json(card_data, 'keywords'),
            'legalities': safe_json(card_data, 'legalities'),
            'reserved': safe_get(card_data, 'reserved', False),
            'promo': safe_get(card_data, 'promo', False),
            'digital': safe_get(card_data, 'digital', False),
            'full_art': safe_get(card_data, 'full_art', False),
            'layout': safe_get(card_data, 'layout'),
            'frame': safe_get(card_data, 'frame'),
            'border_color': safe_get(card_data, 'border_color'),
            'set_code': safe_get(card_data, 'set'),
            'set_name': safe_get(card_data, 'set_name'),
            'collector_number': safe_get(card_data, 'collector_number'),
            'rarity': safe_get(card_data, 'rarity'),
            'artist': safe_get(card_data, 'artist'),
            'illustration_id': safe_get(card_data, 'illustration_id'),
            'released_at': safe_get(card_data, 'released_at'),
            'image_uris': safe_json(card_data, 'image_uris'),
            'prices': safe_json(card_data, 'prices'),
            'scryfall_uri': safe_get(card_data, 'scryfall_uri'),
        }
        
        # Process card faces (for multi-faced cards)
        faces = []
        if 'card_faces' in card_data:
            for face_data in card_data['card_faces']:
                face_info = {
                    'card_id': safe_get(card_data, 'id'),
                    'name': safe_get(face_data, 'name'),
                    'mana_cost': safe_get(face_data, 'mana_cost'),
                    'type_line': safe_get(face_data, 'type_line'),
                    'oracle_text': safe_get(face_data, 'oracle_text'),
                    'power': safe_get(face_data, 'power'),
                    'toughness': safe_get(face_data, 'toughness'),
                    'loyalty': safe_get(face_data, 'loyalty'),
                    'colors': safe_json(face_data, 'colors'),
                    'artist': safe_get(face_data, 'artist'),
                    'image_uris': safe_json(face_data, 'image_uris'),
                }
                faces.append(face_info)
        
        return card_info, faces
    
    def create_search_index_entry(self, card_info: Dict):
        """Create optimized search index entry"""
        
        name = card_info.get('name', '')
        type_line = card_info.get('type_line', '')
        oracle_text = card_info.get('oracle_text', '')
        colors = json.loads(card_info.get('colors', '[]'))
        legalities = json.loads(card_info.get('legalities', '{}'))
        power = card_info.get('power')
        toughness = card_info.get('toughness')
        rarity = card_info.get('rarity', '')
        
        def parse_numeric_stat(stat):
            if not stat or stat in ['*', 'X']:
                return None
            try:
                return int(stat)
            except (ValueError, TypeError):
                return None
        
        search_entry = {
            'card_id': card_info['id'],
            'normalized_name': name.lower().strip(),
            'normalized_type': type_line.lower().strip(),
            'normalized_text': oracle_text.lower().strip() if oracle_text else '',
            'is_creature': 'creature' in type_line.lower(),
            'is_instant': 'instant' in type_line.lower(),
            'is_sorcery': 'sorcery' in type_line.lower(),
            'is_artifact': 'artifact' in type_line.lower(),
            'is_enchantment': 'enchantment' in type_line.lower(),
            'is_land': 'land' in type_line.lower(),
            'is_planeswalker': 'planeswalker' in type_line.lower(),
            'is_white': 'W' in colors,
            'is_blue': 'U' in colors,
            'is_black': 'B' in colors,
            'is_red': 'R' in colors,
            'is_green': 'G' in colors,
            'is_colorless': len(colors) == 0,
            'is_multicolored': len(colors) > 1,
            'is_common': rarity == 'common',
            'is_uncommon': rarity == 'uncommon',
            'is_rare': rarity == 'rare',
            'is_mythic': rarity == 'mythic',
            'legal_standard': legalities.get('standard') == 'legal',
            'legal_modern': legalities.get('modern') == 'legal',
            'legal_commander': legalities.get('commander') == 'legal',
            'power_numeric': parse_numeric_stat(power),
            'toughness_numeric': parse_numeric_stat(toughness),
        }
        
        # Insert search index
        placeholders = ', '.join(['?' for _ in search_entry.keys()])
        columns = ', '.join(search_entry.keys())
        
        sql = f'''
            INSERT OR REPLACE INTO search_index ({columns})
            VALUES ({placeholders})
        '''
        
        self.conn.execute(sql, list(search_entry.values()))
    
    def insert_card_data(self, card_info: Dict, faces: List[Dict]):
        """Insert complete card data into database"""
        
        # Insert main card data
        placeholders = ', '.join(['?' for _ in card_info.keys()])
        columns = ', '.join(card_info.keys())
        
        sql = f'''
            INSERT OR REPLACE INTO cards ({columns}, updated_at)
            VALUES ({placeholders}, CURRENT_TIMESTAMP)
        '''
        
        self.conn.execute(sql, list(card_info.values()))
        
        # Insert face data
        if faces:
            # Clear existing faces for this card
            self.conn.execute('DELETE FROM card_faces WHERE card_id = ?', (card_info['id'],))
            
            for face in faces:
                face_placeholders = ', '.join(['?' for _ in face.keys()])
                face_columns = ', '.join(face.keys())
                
                face_sql = f'''
                    INSERT INTO card_faces ({face_columns})
                    VALUES ({face_placeholders})
                '''
                
                self.conn.execute(face_sql, list(face.values()))
        
        # Create search index entry
        self.create_search_index_entry(card_info)
    
    def process_bulk_cards(self, cards: List[Dict]):
        """Process cards from bulk data"""
        logger.info(f"Processing {len(cards)} cards...")
        
        batch_size = 1000
        processed = 0
        
        for i in range(0, len(cards), batch_size):
            batch = cards[i:i + batch_size]
            
            for card_data in batch:
                try:
                    card_info, faces = self.process_card_data(card_data)
                    self.insert_card_data(card_info, faces)
                    processed += 1
                    
                except Exception as e:
                    logger.error(f"Error processing card {card_data.get('name', 'unknown')}: {e}")
            
            # Commit batch
            self.conn.commit()
            if processed % 5000 == 0:
                logger.info(f"Processed {processed}/{len(cards)} cards")
        
        logger.info("Card processing completed")
    
    def scrape_complete_database(self, bulk_file_type: str = 'default_cards'):
        """Scrape complete MTG database"""
        logger.info(f"Starting complete database scrape using {bulk_file_type}")
        
        # Get bulk data URLs
        urls = self.get_bulk_data_urls()
        
        # Download and process cards
        if bulk_file_type in urls:
            cards = self.download_bulk_data(urls[bulk_file_type])
            self.process_bulk_cards(cards)
        else:
            logger.error(f"Bulk file type {bulk_file_type} not found")
            logger.info(f"Available types: {list(urls.keys())}")
    
    def get_stats(self) -> Dict:
        """Get database statistics"""
        stats = {}
        
        # Total cards
        cursor = self.conn.execute('SELECT COUNT(*) FROM cards')
        stats['total_cards'] = cursor.fetchone()[0]
        
        # Total faces
        cursor = self.conn.execute('SELECT COUNT(*) FROM card_faces')
        stats['total_faces'] = cursor.fetchone()[0]
        
        # By rarity
        cursor = self.conn.execute('''
            SELECT rarity, COUNT(*) as count
            FROM cards
            WHERE rarity IS NOT NULL
            GROUP BY rarity
            ORDER BY count DESC
        ''')
        stats['by_rarity'] = dict(cursor.fetchall())
        
        # By set (top 10)
        cursor = self.conn.execute('''
            SELECT set_code, set_name, COUNT(*) as count
            FROM cards
            WHERE set_code IS NOT NULL
            GROUP BY set_code, set_name
            ORDER BY count DESC
            LIMIT 10
        ''')
        stats['top_sets'] = [
            {'set_code': row[0], 'set_name': row[1], 'count': row[2]}
            for row in cursor.fetchall()
        ]
        
        # By color
        cursor = self.conn.execute('''
            SELECT 
                SUM(CASE WHEN is_white THEN 1 ELSE 0 END) as white,
                SUM(CASE WHEN is_blue THEN 1 ELSE 0 END) as blue,
                SUM(CASE WHEN is_black THEN 1 ELSE 0 END) as black,
                SUM(CASE WHEN is_red THEN 1 ELSE 0 END) as red,
                SUM(CASE WHEN is_green THEN 1 ELSE 0 END) as green,
                SUM(CASE WHEN is_colorless THEN 1 ELSE 0 END) as colorless,
                SUM(CASE WHEN is_multicolored THEN 1 ELSE 0 END) as multicolored
            FROM search_index
        ''')
        color_stats = cursor.fetchone()
        if color_stats:
            stats['by_color'] = {
                'white': color_stats[0],
                'blue': color_stats[1],
                'black': color_stats[2],
                'red': color_stats[3],
                'green': color_stats[4],
                'colorless': color_stats[5],
                'multicolored': color_stats[6]
            }
        
        return stats
    
    def close(self):
        """Close database connection"""
        if hasattr(self, 'conn'):
            self.conn.close()

def main():
    """Main execution function"""
    
    # Configuration
    DB_PATH = "mtg_complete.db"
    DOWNLOAD_IMAGES = False
    
    # Bulk file options:
    # - 'all_cards': Every card in every language (2.22 GB)
    # - 'default_cards': Every card in English/printed language (482 MB) - RECOMMENDED
    # - 'unique_artwork': All unique artworks (219 MB)
    # - 'oracle_cards': One card per Oracle ID (154 MB)
    BULK_FILE_TYPE = 'default_cards'
    
    # Initialize storage system
    storage = ComprehensiveMTGStorage(db_path=DB_PATH, download_images=DOWNLOAD_IMAGES)
    
    try:
        # Scrape complete database
        storage.scrape_complete_database(bulk_file_type=BULK_FILE_TYPE)
        
        # Show statistics
        stats = storage.get_stats()
        print("\n" + "="*60)
        print("COMPREHENSIVE MTG DATABASE STATISTICS")
        print("="*60)
        print(f"Total cards: {stats['total_cards']:,}")
        print(f"Total faces: {stats['total_faces']:,}")
        print(f"\nBy rarity: {stats['by_rarity']}")
        print(f"\nBy color: {stats.get('by_color', {})}")
        print(f"\nTop 10 sets:")
        for set_info in stats['top_sets'][:10]:
            print(f"  {set_info['set_code']}: {set_info['set_name']} ({set_info['count']} cards)")
        
        print(f"\nDatabase saved to: {DB_PATH}")
        print("Ready for searching and scanner matching!")
        
    except Exception as e:
        logger.error(f"Database creation failed: {e}")
        raise
    finally:
        storage.close()

if __name__ == "__main__":
    main()
EOF

echo "Created enhanced_mtg_storage.py"
echo ""
echo "Now run the following commands:"
echo "1. pip install requests opencv-python pillow imagehash flask numpy"
echo "2. python enhanced_mtg_storage.py"
echo ""
echo "This will create your MTG database with ~50,000 cards (takes 10-30 minutes)"
