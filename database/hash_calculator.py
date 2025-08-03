#!/usr/bin/env python3
"""
Hash Calculator - Pre-compute perceptual hashes for all cards
Downloads card images and calculates multiple hash types for fast comparison
"""

import sqlite3
import requests
import json
import time
import os
from PIL import Image
from io import BytesIO
import imagehash
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('hash_calculator.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class HashCalculator:
    """Calculate and store perceptual hashes for MTG cards"""
    
    def __init__(self, db_path='mtg_cards.db', max_workers=4):
        self.db_path = db_path
        self.max_workers = max_workers
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'MTG-Card-Scanner/1.0'
        })
        
        # Create cache directory for images
        self.cache_dir = 'card_images_cache'
        os.makedirs(self.cache_dir, exist_ok=True)
        
        # Hash configuration
        self.hash_size = 32  # Larger hash for better accuracy
        
    def get_cards_needing_hashes(self, limit=None):
        """Get cards that need hash computation"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            query = '''
                SELECT c.id, c.name, c.set_code, c.collector_number, c.image_uris
                FROM cards c
                LEFT JOIN visual_features vf ON c.id = vf.card_id
                WHERE c.image_uris != '{}' 
                AND (vf.phash IS NULL OR vf.phash = '')
                ORDER BY c.released_at DESC, c.set_code, c.collector_number
            '''
            
            if limit:
                query += f' LIMIT {limit}'
            
            cursor.execute(query)
            cards = cursor.fetchall()
            
            logger.info(f"Found {len(cards)} cards needing hash computation")
            return cards
    
    def download_card_image(self, image_uris_json, card_id):
        """Download card image and return PIL Image object"""
        try:
            image_uris = json.loads(image_uris_json)
            
            # Prefer normal size, fall back to other sizes
            image_url = None
            for size in ['normal', 'large', 'small', 'png']:
                if size in image_uris:
                    image_url = image_uris[size]
                    break
            
            if not image_url:
                logger.warning(f"No suitable image URL found for card {card_id}")
                return None
            
            # Check cache first
            cache_filename = f"{card_id}.jpg"
            cache_path = os.path.join(self.cache_dir, cache_filename)
            
            if os.path.exists(cache_path):
                try:
                    return Image.open(cache_path)
                except Exception as e:
                    logger.warning(f"Failed to load cached image {cache_path}: {e}")
                    os.remove(cache_path)
            
            # Download image
            response = self.session.get(image_url, timeout=30)
            response.raise_for_status()
            
            # Load image
            image = Image.open(BytesIO(response.content))
            
            # Convert to RGB if necessary
            if image.mode != 'RGB':
                image = image.convert('RGB')
            
            # Cache the image
            try:
                image.save(cache_path, 'JPEG', quality=85)
            except Exception as e:
                logger.warning(f"Failed to cache image {cache_path}: {e}")
            
            return image
            
        except Exception as e:
            logger.error(f"Failed to download image for card {card_id}: {e}")
            return None
    
    def calculate_hashes(self, image):
        """Calculate multiple perceptual hashes for an image"""
        try:
            hashes = {
                'phash': str(imagehash.phash(image, hash_size=self.hash_size)),
                'dhash': str(imagehash.dhash(image, hash_size=self.hash_size)),
                'ahash': str(imagehash.average_hash(image, hash_size=self.hash_size)),
                'whash': str(imagehash.whash(image, hash_size=self.hash_size))
            }
            return hashes
            
        except Exception as e:
            logger.error(f"Failed to calculate hashes: {e}")
            return None
    
    def extract_text_features(self, image):
        """Extract text features from card image (placeholder for OCR)"""
        # For now, return empty - will be implemented in CV engine
        return {
            'detected_text': '',
            'set_code_region': '',
            'collector_number_region': ''
        }
    
    def process_single_card(self, card_data):
        """Process a single card to calculate its hashes"""
        card_id, name, set_code, collector_number, image_uris = card_data
        
        try:
            # Download image
            image = self.download_card_image(image_uris, card_id)
            if image is None:
                return None, f"Failed to download image for {name}"
            
            # Calculate hashes
            hashes = self.calculate_hashes(image)
            if hashes is None:
                return None, f"Failed to calculate hashes for {name}"
            
            # Extract text features (placeholder)
            text_features = self.extract_text_features(image)
            
            return {
                'card_id': card_id,
                'name': name,
                'set_code': set_code,
                'collector_number': collector_number,
                'hashes': hashes,
                'text_features': text_features
            }, None
            
        except Exception as e:
            return None, f"Error processing {name}: {e}"
    
    def store_hash_results(self, results):
        """Store hash calculation results in database"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            for result in results:
                if result is None:
                    continue
                
                try:
                    cursor.execute('''
                        UPDATE visual_features SET
                            phash = ?,
                            dhash = ?,
                            ahash = ?,
                            whash = ?,
                            ocr_text = ?,
                            computed_at = CURRENT_TIMESTAMP
                        WHERE card_id = ?
                    ''', (
                        result['hashes']['phash'],
                        result['hashes']['dhash'],
                        result['hashes']['ahash'],
                        result['hashes']['whash'],
                        json.dumps(result['text_features']),
                        result['card_id']
                    ))
                    
                except Exception as e:
                    logger.error(f"Failed to store results for {result['name']}: {e}")
            
            conn.commit()
    
    def calculate_all_hashes(self, batch_size=100, limit=None):
        """Calculate hashes for all cards in parallel"""
        logger.info("Starting hash calculation for all cards...")
        start_time = time.time()
        
        # Get cards needing hashes
        cards = self.get_cards_needing_hashes(limit)
        
        if not cards:
            logger.info("No cards need hash calculation")
            return True
        
        total_cards = len(cards)
        processed = 0
        errors = 0
        
        # Process in batches
        for i in range(0, total_cards, batch_size):
            batch = cards[i:i + batch_size]
            batch_start = time.time()
            
            logger.info(f"Processing batch {i//batch_size + 1}/{(total_cards + batch_size - 1)//batch_size} "
                       f"({len(batch)} cards)")
            
            # Process batch in parallel
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                future_to_card = {executor.submit(self.process_single_card, card): card for card in batch}
                batch_results = []
                
                for future in as_completed(future_to_card):
                    card = future_to_card[future]
                    try:
                        result, error = future.result()
                        if result:
                            batch_results.append(result)
                            processed += 1
                        else:
                            logger.warning(error)
                            errors += 1
                    except Exception as e:
                        logger.error(f"Exception processing card {card[1]}: {e}")
                        errors += 1
            
            # Store results
            if batch_results:
                self.store_hash_results(batch_results)
            
            batch_time = time.time() - batch_start
            logger.info(f"Batch completed in {batch_time:.2f}s. "
                       f"Progress: {processed}/{total_cards} "
                       f"({100*processed/total_cards:.1f}%)")
            
            # Rate limiting to be nice to image servers
            time.sleep(1)
        
        total_time = time.time() - start_time
        logger.info(f"Hash calculation completed in {total_time:.2f} seconds")
        logger.info(f"Successfully processed: {processed} cards")
        logger.info(f"Errors: {errors} cards")
        
        return errors == 0
    
    def get_hash_statistics(self):
        """Get statistics about hash computation"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute('SELECT COUNT(*) FROM cards')
            total_cards = cursor.fetchone()[0]
            
            cursor.execute('SELECT COUNT(*) FROM visual_features WHERE phash IS NOT NULL')
            hashed_cards = cursor.fetchone()[0]
            
            cursor.execute('''
                SELECT COUNT(*) FROM cards c
                LEFT JOIN visual_features vf ON c.id = vf.card_id
                WHERE c.image_uris != '{}' AND (vf.phash IS NULL OR vf.phash = '')
            ''')
            remaining_cards = cursor.fetchone()[0]
            
            return {
                'total_cards': total_cards,
                'cards_with_hashes': hashed_cards,
                'cards_needing_hashes': remaining_cards,
                'completion_percentage': (hashed_cards / total_cards * 100) if total_cards > 0 else 0
            }
    
    def cleanup_cache(self, keep_recent_days=7):
        """Clean up old cached images"""
        logger.info(f"Cleaning up cached images older than {keep_recent_days} days")
        
        cutoff_time = time.time() - (keep_recent_days * 24 * 60 * 60)
        removed = 0
        
        for filename in os.listdir(self.cache_dir):
            filepath = os.path.join(self.cache_dir, filename)
            if os.path.isfile(filepath) and os.path.getmtime(filepath) < cutoff_time:
                try:
                    os.remove(filepath)
                    removed += 1
                except Exception as e:
                    logger.warning(f"Failed to remove {filepath}: {e}")
        
        logger.info(f"Removed {removed} cached images")

def main():
    """Main entry point"""
    print("🔢 MTG Card Scanner - Hash Calculator")
    print("=" * 50)
    
    calculator = HashCalculator()
    
    # Show initial statistics
    stats = calculator.get_hash_statistics()
    print(f"\nInitial Statistics:")
    print(f"Total cards: {stats['total_cards']:,}")
    print(f"Cards with hashes: {stats['cards_with_hashes']:,}")
    print(f"Cards needing hashes: {stats['cards_needing_hashes']:,}")
    print(f"Completion: {stats['completion_percentage']:.1f}%")
    
    if stats['cards_needing_hashes'] == 0:
        print("\n✅ All cards already have computed hashes!")
        return 0
    
    print(f"\n🚀 Starting hash calculation for {stats['cards_needing_hashes']:,} cards...")
    
    # Calculate hashes
    if calculator.calculate_all_hashes():
        print("\n✅ Hash calculation completed successfully!")
        
        # Show final statistics
        final_stats = calculator.get_hash_statistics()
        print(f"\nFinal Statistics:")
        print(f"Total cards: {final_stats['total_cards']:,}")
        print(f"Cards with hashes: {final_stats['cards_with_hashes']:,}")
        print(f"Completion: {final_stats['completion_percentage']:.1f}%")
        
        print("\nNext steps:")
        print("1. Test the CV engine: cd ../cv-engine && python card_detector.py")
        print("2. Start the backend server: cd ../backend && npm start")
    else:
        print("\n⚠️ Hash calculation completed with some errors!")
        print("Check the log file for details.")
        return 1
    
    return 0

if __name__ == '__main__':
    exit(main())