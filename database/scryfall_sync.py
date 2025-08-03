#!/usr/bin/env python3
"""
Scryfall API Integration - Download complete MTG card database
Fetches all cards from Scryfall API and stores them in local SQLite database
"""

import requests
import sqlite3
import json
import time
import os
from urllib.parse import urlparse
from datetime import datetime
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('scryfall_sync.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class ScryfallSync:
    """Download and sync complete Scryfall card database"""
    
    def __init__(self, db_path='mtg_cards.db'):
        self.db_path = db_path
        self.base_url = 'https://api.scryfall.com'
        self.bulk_data_url = f'{self.base_url}/bulk-data'
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'MTG-Card-Scanner/1.0'
        })
        
        # Rate limiting for Scryfall API (100ms between requests)
        self.request_delay = 0.1
        
    def create_database_schema(self):
        """Create SQLite database schema for MTG cards"""
        logger.info("Creating database schema...")
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Main cards table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS cards (
                    id TEXT PRIMARY KEY,
                    oracle_id TEXT,
                    name TEXT NOT NULL,
                    set_code TEXT NOT NULL,
                    collector_number TEXT NOT NULL,
                    released_at DATE,
                    mana_cost TEXT,
                    cmc REAL,
                    type_line TEXT,
                    oracle_text TEXT,
                    colors TEXT,
                    color_identity TEXT,
                    rarity TEXT,
                    artist TEXT,
                    image_uris TEXT,
                    prices TEXT,
                    legalities TEXT,
                    reserved BOOLEAN DEFAULT FALSE,
                    metadata TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Visual features table for hashes
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS visual_features (
                    card_id TEXT PRIMARY KEY,
                    phash TEXT,
                    dhash TEXT,
                    ahash TEXT,
                    whash TEXT,
                    ssim_features TEXT,
                    ocr_text TEXT,
                    computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (card_id) REFERENCES cards (id)
                )
            ''')
            
            # Sets table for metadata
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sets (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    set_type TEXT,
                    released_at DATE,
                    card_count INTEGER,
                    digital BOOLEAN DEFAULT FALSE,
                    foil_only BOOLEAN DEFAULT FALSE,
                    scryfall_uri TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Create indexes for fast lookups
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_cards_name ON cards (name)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_cards_set_code ON cards (set_code)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_cards_collector ON cards (set_code, collector_number)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_visual_phash ON visual_features (phash)')
            
            logger.info("Database schema created successfully")
    
    def get_bulk_data_info(self):
        """Get bulk data download URLs from Scryfall"""
        logger.info("Fetching bulk data information from Scryfall...")
        
        try:
            response = self.session.get(self.bulk_data_url)
            response.raise_for_status()
            
            bulk_data = response.json()
            
            # Find the default cards bulk data
            for data_source in bulk_data['data']:
                if data_source['type'] == 'default_cards':
                    logger.info(f"Found default cards bulk data: {data_source['name']}")
                    logger.info(f"Size: {data_source['size']} bytes")
                    logger.info(f"Updated: {data_source['updated_at']}")
                    return data_source['download_uri']
            
            raise ValueError("Default cards bulk data not found")
            
        except Exception as e:
            logger.error(f"Failed to get bulk data info: {e}")
            raise
    
    def download_bulk_data(self, download_url):
        """Download bulk card data from Scryfall"""
        logger.info(f"Downloading bulk card data from: {download_url}")
        
        try:
            # Stream download for large files
            response = self.session.get(download_url, stream=True)
            response.raise_for_status()
            
            # Parse JSON data
            cards_data = response.json()
            logger.info(f"Downloaded {len(cards_data)} cards")
            return cards_data
            
        except Exception as e:
            logger.error(f"Failed to download bulk data: {e}")
            raise
    
    def store_cards(self, cards_data):
        """Store cards data in SQLite database"""
        logger.info("Storing cards in database...")
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Clear existing cards (for full refresh)
            cursor.execute('DELETE FROM cards')
            cursor.execute('DELETE FROM visual_features')
            
            cards_inserted = 0
            sets_seen = set()
            
            for card in cards_data:
                try:
                    # Extract card data
                    card_id = card.get('id')
                    oracle_id = card.get('oracle_id')
                    name = card.get('name')
                    set_code = card.get('set')
                    collector_number = card.get('collector_number')
                    released_at = card.get('released_at')
                    mana_cost = card.get('mana_cost', '')
                    cmc = card.get('cmc', 0)
                    type_line = card.get('type_line', '')
                    oracle_text = card.get('oracle_text', '')
                    colors = json.dumps(card.get('colors', []))
                    color_identity = json.dumps(card.get('color_identity', []))
                    rarity = card.get('rarity')
                    artist = card.get('artist')
                    image_uris = json.dumps(card.get('image_uris', {}))
                    prices = json.dumps(card.get('prices', {}))
                    legalities = json.dumps(card.get('legalities', {}))
                    reserved = card.get('reserved', False)
                    
                    # Store additional metadata as JSON
                    metadata = {
                        'layout': card.get('layout'),
                        'border_color': card.get('border_color'),
                        'frame': card.get('frame'),
                        'security_stamp': card.get('security_stamp'),
                        'power': card.get('power'),
                        'toughness': card.get('toughness'),
                        'loyalty': card.get('loyalty'),
                        'keywords': card.get('keywords', []),
                    }
                    
                    # Insert card
                    cursor.execute('''
                        INSERT OR REPLACE INTO cards (
                            id, oracle_id, name, set_code, collector_number,
                            released_at, mana_cost, cmc, type_line, oracle_text,
                            colors, color_identity, rarity, artist, image_uris,
                            prices, legalities, reserved, metadata
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        card_id, oracle_id, name, set_code, collector_number,
                        released_at, mana_cost, cmc, type_line, oracle_text,
                        colors, color_identity, rarity, artist, image_uris,
                        prices, legalities, reserved, json.dumps(metadata)
                    ))
                    
                    # Initialize visual features entry
                    cursor.execute('''
                        INSERT OR REPLACE INTO visual_features (card_id)
                        VALUES (?)
                    ''', (card_id,))
                    
                    cards_inserted += 1
                    sets_seen.add(set_code)
                    
                    if cards_inserted % 1000 == 0:
                        logger.info(f"Inserted {cards_inserted} cards...")
                        conn.commit()
                
                except Exception as e:
                    logger.warning(f"Failed to insert card {card.get('name', 'unknown')}: {e}")
                    continue
            
            conn.commit()
            logger.info(f"Successfully inserted {cards_inserted} cards from {len(sets_seen)} sets")
    
    def sync_sets(self):
        """Download and store set information"""
        logger.info("Syncing set information...")
        
        try:
            response = self.session.get(f'{self.base_url}/sets')
            response.raise_for_status()
            sets_data = response.json()
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('DELETE FROM sets')
                
                for set_info in sets_data['data']:
                    cursor.execute('''
                        INSERT OR REPLACE INTO sets (
                            code, name, set_type, released_at, card_count,
                            digital, foil_only, scryfall_uri
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        set_info.get('code'),
                        set_info.get('name'),
                        set_info.get('set_type'),
                        set_info.get('released_at'),
                        set_info.get('card_count'),
                        set_info.get('digital', False),
                        set_info.get('foil_only', False),
                        set_info.get('scryfall_uri')
                    ))
                
                conn.commit()
                logger.info(f"Synced {len(sets_data['data'])} sets")
                
        except Exception as e:
            logger.error(f"Failed to sync sets: {e}")
    
    def get_database_stats(self):
        """Get statistics about the local database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('SELECT COUNT(*) FROM cards')
                card_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(DISTINCT set_code) FROM cards')
                set_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(*) FROM visual_features WHERE phash IS NOT NULL')
                hashed_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(*) FROM sets')
                total_sets = cursor.fetchone()[0]
                
                stats = {
                    'total_cards': card_count,
                    'unique_sets_with_cards': set_count,
                    'total_sets': total_sets,
                    'cards_with_hashes': hashed_count,
                    'database_size_mb': os.path.getsize(self.db_path) / (1024 * 1024) if os.path.exists(self.db_path) else 0
                }
                
                return stats
                
        except Exception as e:
            logger.error(f"Failed to get database stats: {e}")
            return {}
    
    def full_sync(self):
        """Perform complete synchronization with Scryfall"""
        logger.info("Starting full Scryfall synchronization...")
        start_time = time.time()
        
        try:
            # Create database schema
            self.create_database_schema()
            
            # Download bulk data
            download_url = self.get_bulk_data_info()
            cards_data = self.download_bulk_data(download_url)
            
            # Store cards
            self.store_cards(cards_data)
            
            # Sync sets
            self.sync_sets()
            
            # Show final stats
            stats = self.get_database_stats()
            
            elapsed_time = time.time() - start_time
            logger.info(f"Synchronization completed in {elapsed_time:.2f} seconds")
            logger.info(f"Database statistics: {json.dumps(stats, indent=2)}")
            
            return True
            
        except Exception as e:
            logger.error(f"Synchronization failed: {e}")
            return False

def main():
    """Main entry point"""
    print("🃏 MTG Card Scanner - Scryfall Database Sync")
    print("=" * 50)
    
    syncer = ScryfallSync()
    
    if syncer.full_sync():
        print("\n✅ Scryfall synchronization completed successfully!")
        print("\nNext steps:")
        print("1. Run hash computation: python hash_calculator.py")
        print("2. Start the backend server: cd ../backend && npm start")
    else:
        print("\n❌ Scryfall synchronization failed!")
        return 1
    
    return 0

if __name__ == '__main__':
    exit(main())