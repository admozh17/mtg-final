#!/usr/bin/env python3
"""
MTG Card Search Web Interface - Fixed Version
"""

from flask import Flask, render_template, request, jsonify, send_from_directory
import sqlite3
import json
import os
from datetime import datetime
import re

app = Flask(__name__)

class MTGWebSearch:
    def __init__(self, db_path="mtg_complete.db"):  # Fixed database name
        self.db_path = db_path
    
    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def search_cards(self, query, limit=50):
        """Search cards with web-friendly response"""
        conn = self.get_connection()
        
        # Simple search for now
        if not query:
            sql = '''
                SELECT c.id, c.name, c.mana_cost, c.cmc, c.type_line, 
                       c.set_code, c.set_name, c.rarity, c.artist, 
                       c.image_uris, c.colors, c.oracle_text, c.scryfall_uri
                FROM cards c
                ORDER BY c.name
                LIMIT ?
            '''
            params = [limit]
        else:
            sql = '''
                SELECT c.id, c.name, c.mana_cost, c.cmc, c.type_line, 
                       c.set_code, c.set_name, c.rarity, c.artist, 
                       c.image_uris, c.colors, c.oracle_text, c.scryfall_uri
                FROM cards c
                WHERE LOWER(c.name) LIKE LOWER(?)
                   OR LOWER(c.type_line) LIKE LOWER(?)
                   OR LOWER(c.oracle_text) LIKE LOWER(?)
                ORDER BY 
                    CASE WHEN LOWER(c.name) LIKE LOWER(?) THEN 1 ELSE 2 END,
                    c.name
                LIMIT ?
            '''
            search_term = f"%{query}%"
            exact_term = f"{query}%"
            params = [search_term, search_term, search_term, exact_term, limit]
        
        cursor = conn.execute(sql, params)
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            image_uris = json.loads(row['image_uris']) if row['image_uris'] else {}
            colors = json.loads(row['colors']) if row['colors'] else []
            
            result = {
                'id': row['id'],
                'name': row['name'],
                'mana_cost': row['mana_cost'] or '',
                'cmc': row['cmc'] or 0,
                'type_line': row['type_line'] or '',
                'set_code': row['set_code'] or '',
                'set_name': row['set_name'] or '',
                'rarity': row['rarity'] or '',
                'artist': row['artist'] or '',
                'oracle_text': row['oracle_text'] or '',
                'image_url': image_uris.get('normal', image_uris.get('large', '')),
                'image_small': image_uris.get('small', ''),
                'scryfall_uri': row['scryfall_uri'] or '',
                'colors': colors
            }
            results.append(result)
        
        conn.close()
        return results
    
    def get_card_details(self, card_id):
        """Get detailed information for a specific card"""
        conn = self.get_connection()
        
        cursor = conn.execute('''
            SELECT c.*, cf.name as face_name, cf.image_uris as face_image_uris
            FROM cards c
            LEFT JOIN card_faces cf ON c.id = cf.card_id
            WHERE c.id = ?
        ''', (card_id,))
        
        rows = cursor.fetchall()
        if not rows:
            conn.close()
            return None
        
        # Build card details
        row = rows[0]
        details = {
            'id': row['id'],
            'name': row['name'],
            'mana_cost': row['mana_cost'] or '',
            'cmc': row['cmc'] or 0,
            'type_line': row['type_line'] or '',
            'oracle_text': row['oracle_text'] or '',
            'power': row['power'],
            'toughness': row['toughness'],
            'loyalty': row['loyalty'],
            'colors': json.loads(row['colors']) if row['colors'] else [],
            'color_identity': json.loads(row['color_identity']) if row['color_identity'] else [],
            'keywords': json.loads(row['keywords']) if row['keywords'] else [],
            'legalities': json.loads(row['legalities']) if row['legalities'] else {},
            'set_code': row['set_code'] or '',
            'set_name': row['set_name'] or '',
            'rarity': row['rarity'] or '',
            'artist': row['artist'] or '',
            'collector_number': row['collector_number'] or '',
            'released_at': row['released_at'],
            'image_uris': json.loads(row['image_uris']) if row['image_uris'] else {},
            'scryfall_uri': row['scryfall_uri'],
            'faces': []
        }
        
        # Add faces if multi-faced card
        for row in rows:
            if row['face_name']:
                face_image_uris = json.loads(row['face_image_uris']) if row['face_image_uris'] else {}
                face = {
                    'name': row['face_name'],
                    'image_url': face_image_uris.get('normal', face_image_uris.get('large', ''))
                }
                if face not in details['faces']:
                    details['faces'].append(face)
        
        conn.close()
        return details
    
    def get_stats(self):
        """Get database statistics"""
        conn = self.get_connection()
        
        stats = {}
        
        # Total cards
        cursor = conn.execute('SELECT COUNT(*) FROM cards')
        stats['total_cards'] = cursor.fetchone()[0]
        
        # Total prints
        cursor = conn.execute('SELECT COUNT(*) FROM cards')
        stats['total_prints'] = cursor.fetchone()[0]
        
        # By rarity
        cursor = conn.execute('''
            SELECT rarity, COUNT(*) as count
            FROM cards
            WHERE rarity IS NOT NULL
            GROUP BY rarity
            ORDER BY count DESC
        ''')
        stats['by_rarity'] = [{'rarity': row['rarity'], 'count': row['count']} for row in cursor.fetchall()]
        
        # By set (top 10)
        cursor = conn.execute('''
            SELECT set_code, set_name, COUNT(*) as count
            FROM cards
            WHERE set_code IS NOT NULL
            GROUP BY set_code, set_name
            ORDER BY count DESC
            LIMIT 10
        ''')
        stats['top_sets'] = [{'set_code': row['set_code'], 'set_name': row['set_name'], 'count': row['count']} for row in cursor.fetchall()]
        
        conn.close()
        return stats

# Initialize search engine
search_engine = MTGWebSearch()

@app.route('/')
def index():
    """Main search page"""
    return '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MTG Card Search</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f5;
        }
        .container {
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            padding: 20px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        .header {
            text-align: center;
            margin-bottom: 30px;
        }
        .search-box {
            width: 100%;
            max-width: 600px;
            margin: 0 auto 20px;
            position: relative;
        }
        .search-input {
            width: 100%;
            padding: 12px 20px;
            font-size: 16px;
            border: 2px solid #ddd;
            border-radius: 25px;
            outline: none;
            transition: border-color 0.3s;
            box-sizing: border-box;
        }
        .search-input:focus {
            border-color: #007bff;
        }
        .results {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
            gap: 20px;
            margin-top: 20px;
        }
        .card {
            border: 1px solid #ddd;
            border-radius: 8px;
            padding: 15px;
            background: white;
            transition: transform 0.2s, box-shadow 0.2s;
            display: flex;
            flex-direction: column;
        }
        .card:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }
        .card-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 10px;
        }
        .card-name {
            font-weight: bold;
            font-size: 16px;
            color: #333;
            flex: 1;
        }
        .mana-cost {
            font-family: monospace;
            color: #666;
            font-size: 14px;
            margin-left: 10px;
        }
        .card-type {
            color: #666;
            font-size: 14px;
            margin-bottom: 10px;
        }
        .card-set {
            font-size: 12px;
            color: #888;
            margin-bottom: 10px;
        }
        .card-image {
            width: 100%;
            max-width: 250px;
            height: auto;
            border-radius: 4px;
            margin: 10px auto;
            display: block;
        }
        .oracle-text {
            font-size: 13px;
            color: #555;
            margin-top: 10px;
            line-height: 1.4;
            flex: 1;
        }
        .rarity {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: bold;
            text-transform: uppercase;
        }
        .rarity.common { background: #e9e9e9; color: #333; }
        .rarity.uncommon { background: #c0c0c0; color: #333; }
        .rarity.rare { background: #ffd700; color: #333; }
        .rarity.mythic { background: #ff4500; color: white; }
        .rarity.special { background: #9966cc; color: white; }
        .loading {
            text-align: center;
            padding: 20px;
            color: #666;
        }
        .no-results {
            text-align: center;
            padding: 40px;
            color: #666;
        }
        .stats {
            margin-top: 30px;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 8px;
        }
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
        }
        .stat-item {
            text-align: center;
        }
        .stat-number {
            font-size: 24px;
            font-weight: bold;
            color: #007bff;
        }
        .stat-label {
            font-size: 14px;
            color: #666;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🃏 MTG Card Search</h1>
            <p>Search your local Magic: The Gathering card database</p>
        </div>
        
        <div class="search-box">
            <input type="text" id="searchInput" class="search-input" placeholder="Enter card name, type, or text... (e.g., Lightning Bolt)">
        </div>
        
        <div id="results" class="results"></div>
        
        <div class="stats">
            <h3>📊 Database Statistics</h3>
            <div id="stats" class="stats-grid"></div>
        </div>
    </div>

    <script>
        let searchTimeout;
        
        function searchCards(query) {
            const resultsDiv = document.getElementById('results');
            
            if (!query) {
                loadRandomCards();
                return;
            }
            
            resultsDiv.innerHTML = '<div class="loading">🔍 Searching...</div>';
            
            fetch(`/api/search?q=${encodeURIComponent(query)}&limit=50`)
                .then(response => response.json())
                .then(data => {
                    displayResults(data.results);
                })
                .catch(error => {
                    resultsDiv.innerHTML = '<div class="no-results">❌ Error searching cards</div>';
                    console.error('Search error:', error);
                });
        }
        
        function loadRandomCards() {
            const resultsDiv = document.getElementById('results');
            resultsDiv.innerHTML = '<div class="loading">📦 Loading random cards...</div>';
            
            fetch('/api/search?limit=20')
                .then(response => response.json())
                .then(data => {
                    displayResults(data.results);
                })
                .catch(error => {
                    resultsDiv.innerHTML = '<div class="no-results">❌ Error loading cards</div>';
                    console.error('Load error:', error);
                });
        }
        
        function displayResults(results) {
            const resultsDiv = document.getElementById('results');
            
            if (results.length === 0) {
                resultsDiv.innerHTML = '<div class="no-results">🚫 No cards found</div>';
                return;
            }
            
            resultsDiv.innerHTML = results.map(card => `
                <div class="card">
                    <div class="card-header">
                        <div class="card-name">${card.name}</div>
                        <div class="mana-cost">${card.mana_cost}</div>
                    </div>
                    <div class="card-type">${card.type_line}</div>
                    <div class="card-set">
                        ${card.set_name} (${card.set_code}) • 
                        <span class="rarity ${card.rarity}">${card.rarity}</span>
                    </div>
                    ${card.image_url ? `<img src="${card.image_url}" alt="${card.name}" class="card-image" loading="lazy">` : ''}
                    ${card.oracle_text ? `<div class="oracle-text">${card.oracle_text}</div>` : ''}
                    ${card.scryfall_uri ? `<div style="margin-top: 10px;"><a href="${card.scryfall_uri}" target="_blank" style="font-size: 12px; color: #007bff;">View on Scryfall →</a></div>` : ''}
                </div>
            `).join('');
        }
        
        function loadStats() {
            fetch('/api/stats')
                .then(response => response.json())
                .then(stats => {
                    const statsDiv = document.getElementById('stats');
                    statsDiv.innerHTML = `
                        <div class="stat-item">
                            <div class="stat-number">${stats.total_cards.toLocaleString()}</div>
                            <div class="stat-label">Total Cards</div>
                        </div>
                        <div class="stat-item">
                            <div class="stat-number">${stats.by_rarity.length}</div>
                            <div class="stat-label">Rarities</div>
                        </div>
                        <div class="stat-item">
                            <div class="stat-number">${stats.top_sets.length}</div>
                            <div class="stat-label">Sets (Top 10)</div>
                        </div>
                        <div class="stat-item">
                            <div class="stat-number">🎯</div>
                            <div class="stat-label">Ready to Search!</div>
                        </div>
                    `;
                })
                .catch(error => {
                    console.error('Stats loading error:', error);
                });
        }
        
        // Event listeners
        document.getElementById('searchInput').addEventListener('input', function() {
            clearTimeout(searchTimeout);
            const query = this.value.trim();
            
            if (query.length >= 2) {
                searchTimeout = setTimeout(() => searchCards(query), 300);
            } else if (query.length === 0) {
                loadRandomCards();
            }
        });
        
        // Load initial content
        loadRandomCards();
        loadStats();
    </script>
</body>
</html>
    '''

@app.route('/api/search')
def api_search():
    """API endpoint for card search"""
    query = request.args.get('q', '')
    limit = int(request.args.get('limit', 25))
    
    results = search_engine.search_cards(query, limit)
    return jsonify({
        'query': query,
        'results': results,
        'count': len(results)
    })

@app.route('/api/card/<card_id>')
def api_card_details(card_id):
    """API endpoint for card details"""
    details = search_engine.get_card_details(card_id)
    if details:
        return jsonify(details)
    else:
        return jsonify({'error': 'Card not found'}), 404

@app.route('/api/stats')
def api_stats():
    """API endpoint for database statistics"""
    stats = search_engine.get_stats()
    return jsonify(stats)

if __name__ == '__main__':
    print("🚀 Starting MTG Card Search Web Interface...")
    print(f"📁 Using database: {search_engine.db_path}")
    print("🌐 Visit http://localhost:8080 to use the search interface")
    print("🔍 Try searching for: Lightning Bolt, Black Lotus, Jace, etc.")
    print("💡 Tip: Leave search empty to see random cards")
    
    app.run(debug=True, host='0.0.0.0', port=8080)  # Using port 8080 instead of 5000
