#!/usr/bin/env python3
"""
View MTG card images from your database
"""

import sqlite3
import json
import webbrowser
from typing import List, Dict

class MTGImageViewer:
    def __init__(self, db_path: str = "mtg_complete.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
    
    def search_with_images(self, query: str, limit: int = 10) -> List[Dict]:
        """Search cards and return with image URLs"""
        cursor = self.conn.execute('''
            SELECT name, mana_cost, type_line, set_code, set_name, rarity, 
                   artist, image_uris, scryfall_uri
            FROM cards
            WHERE LOWER(name) LIKE LOWER(?)
            ORDER BY name
            LIMIT ?
        ''', (f'%{query}%', limit))
        
        results = []
        for row in cursor.fetchall():
            image_uris = json.loads(row['image_uris']) if row['image_uris'] else {}
            
            result = {
                'name': row['name'],
                'mana_cost': row['mana_cost'] or '',
                'type_line': row['type_line'] or '',
                'set_code': row['set_code'] or '',
                'set_name': row['set_name'] or '',
                'rarity': row['rarity'] or '',
                'artist': row['artist'] or '',
                'scryfall_uri': row['scryfall_uri'] or '',
                'image_urls': {
                    'small': image_uris.get('small', ''),
                    'normal': image_uris.get('normal', ''),
                    'large': image_uris.get('large', ''),
                    'art_crop': image_uris.get('art_crop', ''),
                    'border_crop': image_uris.get('border_crop', '')
                }
            }
            results.append(result)
        
        return results
    
    def display_card_info(self, card: Dict):
        """Display card information with image URLs"""
        print(f"\n{'='*60}")
        print(f"Name: {card['name']}")
        print(f"Mana Cost: {card['mana_cost']}")
        print(f"Type: {card['type_line']}")
        print(f"Set: {card['set_name']} ({card['set_code']}) - {card['rarity'].title()}")
        print(f"Artist: {card['artist']}")
        print(f"Scryfall Page: {card['scryfall_uri']}")
        print(f"\nImage URLs:")
        for size, url in card['image_urls'].items():
            if url:
                print(f"  {size.title()}: {url}")
        print(f"{'='*60}")
    
    def open_image_in_browser(self, image_url: str):
        """Open image in default browser"""
        if image_url:
            webbrowser.open(image_url)
            print(f"Opening image in browser: {image_url}")
        else:
            print("No image URL available")
    
    def close(self):
        self.conn.close()

def main():
    viewer = MTGImageViewer()
    
    print("MTG Card Image Viewer")
    print("Commands:")
    print("  <card name> - Search for cards")
    print("  show <number> - Show detailed info for result number")
    print("  open <number> - Open card image in browser")
    print("  quit - Exit")
    print()
    
    last_results = []
    
    while True:
        command = input("Image Viewer> ").strip()
        
        if command.lower() in ['quit', 'exit', 'q']:
            break
        
        if command.startswith('show '):
            try:
                num = int(command.split()[1]) - 1
                if 0 <= num < len(last_results):
                    viewer.display_card_info(last_results[num])
                else:
                    print("Invalid number")
            except (ValueError, IndexError):
                print("Usage: show <number>")
        
        elif command.startswith('open '):
            try:
                num = int(command.split()[1]) - 1
                if 0 <= num < len(last_results):
                    card = last_results[num]
                    image_url = card['image_urls'].get('normal') or card['image_urls'].get('large')
                    viewer.open_image_in_browser(image_url)
                else:
                    print("Invalid number")
            except (ValueError, IndexError):
                print("Usage: open <number>")
        
        else:
            # Search for cards
            results = viewer.search_with_images(command)
            last_results = results
            
            if results:
                print(f"\nFound {len(results)} results:")
                for i, card in enumerate(results, 1):
                    has_image = bool(card['image_urls'].get('normal'))
                    image_indicator = "📷" if has_image else "❌"
                    print(f"{i:2d}. {card['name']} {card['mana_cost']} [{card['set_code']}] {image_indicator}")
                
                print(f"\nUse 'show <number>' for details or 'open <number>' to view image")
            else:
                print("No results found")
        
        print()
    
    viewer.close()

if __name__ == "__main__":
    main()
