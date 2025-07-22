#!/usr/bin/env python3
"""
MTG Card Search Interface
Provides advanced search capabilities for the MTG card database.
"""

import sqlite3
import json
import re
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from datetime import datetime
import argparse


@dataclass
class SearchResult:
    """Represents a single search result"""

    card_id: str
    name: str
    mana_cost: str
    cmc: float
    type_line: str
    oracle_text: str
    set_code: str
    set_name: str
    rarity: str
    artist: str
    image_uris: Dict
    colors: List[str]
    color_identity: List[str]


class MTGSearchEngine:
    """Advanced search engine for MTG cards"""

    def __init__(self, db_path: str = "mtg_cards.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row

        # Color abbreviations
        self.color_abbrev = {
            "w": "W",
            "white": "W",
            "u": "U",
            "blue": "U",
            "b": "B",
            "black": "B",
            "r": "R",
            "red": "R",
            "g": "G",
            "green": "G",
            "c": "C",
            "colorless": "C",
        }

        # Rarity abbreviations
        self.rarity_abbrev = {
            "c": "common",
            "common": "common",
            "u": "uncommon",
            "uncommon": "uncommon",
            "r": "rare",
            "rare": "rare",
            "m": "mythic",
            "mythic": "mythic",
            "s": "special",
            "special": "special",
            "b": "bonus",
            "bonus": "bonus",
        }

    def parse_search_query(self, query: str) -> Dict[str, Any]:
        """Parse Scryfall-style search query"""
        filters = {}

        # Extract quoted strings first
        quoted_pattern = r'"([^"]+)"'
        quoted_matches = re.findall(quoted_pattern, query)

        # Remove quoted strings from query for processing
        query_no_quotes = re.sub(quoted_pattern, "", query)

        # Split by spaces and process each part
        parts = query_no_quotes.split()

        for part in parts:
            if ":" in part:
                key, value = part.split(":", 1)
                key = key.lower()

                # Handle different filter types
                if key == "c" or key == "color":
                    filters["colors"] = self._parse_colors(value)
                elif key == "id" or key == "identity":
                    filters["color_identity"] = self._parse_colors(value)
                elif key == "cmc" or key == "mv":
                    filters["cmc"] = self._parse_numeric(value)
                elif key == "type" or key == "t":
                    filters["type"] = value.lower()
                elif key == "oracle" or key == "o":
                    filters["oracle_text"] = value.lower()
                elif key == "set" or key == "s":
                    filters["set_code"] = value.upper()
                elif key == "rarity" or key == "r":
                    filters["rarity"] = self.rarity_abbrev.get(
                        value.lower(), value.lower()
                    )
                elif key == "artist" or key == "a":
                    filters["artist"] = value.lower()
                elif key == "format" or key == "f":
                    filters["format"] = value.lower()
                elif key == "is":
                    filters["is"] = value.lower()
                elif key == "name" or key == "n":
                    filters["name"] = value.lower()
                elif key == "power" or key == "pow":
                    filters["power"] = self._parse_numeric(value)
                elif key == "toughness" or key == "tou":
                    filters["toughness"] = self._parse_numeric(value)
                elif key == "loyalty" or key == "loy":
                    filters["loyalty"] = self._parse_numeric(value)
            else:
                # Default to name search if no prefix
                if "name" not in filters:
                    filters["name"] = part.lower()
                else:
                    filters["name"] += " " + part.lower()

        # Add quoted strings to name search
        if quoted_matches:
            quoted_text = " ".join(quoted_matches).lower()
            if "name" not in filters:
                filters["name"] = quoted_text
            else:
                filters["name"] += " " + quoted_text

        return filters

    def _parse_colors(self, color_str: str) -> List[str]:
        """Parse color string into list of colors"""
        colors = []
        color_str = color_str.lower()

        # Handle color combinations
        for char in color_str:
            if char in self.color_abbrev:
                color = self.color_abbrev[char]
                if color not in colors:
                    colors.append(color)

        return colors

    def _parse_numeric(self, value: str) -> Tuple[str, float]:
        """Parse numeric comparison (e.g., >=3, <5, =2)"""
        if value.startswith(">="):
            return (">=", float(value[2:]))
        elif value.startswith("<="):
            return ("<=", float(value[2:]))
        elif value.startswith(">"):
            return (">", float(value[1:]))
        elif value.startswith("<"):
            return ("<", float(value[1:]))
        elif value.startswith("="):
            return ("=", float(value[1:]))
        else:
            return ("=", float(value))

    def build_sql_query(self, filters: Dict[str, Any]) -> Tuple[str, List]:
        """Build SQL query from filters"""
        base_query = """
            SELECT DISTINCT 
                cp.id, cp.name, cp.mana_cost, c.cmc, c.type_line, c.oracle_text,
                cp.set_code, cp.set_name, cp.rarity, cp.artist, cp.image_uris,
                c.colors, c.color_identity, c.power, c.toughness, c.loyalty,
                c.legalities, cp.released_at, cp.scryfall_uri
            FROM card_prints cp
            JOIN cards c ON cp.oracle_id = c.oracle_id
            WHERE 1=1
        """

        conditions = []
        params = []

        # Name search
        if "name" in filters:
            conditions.append("LOWER(cp.name) LIKE ?")
            params.append(f"%{filters['name']}%")

        # Color filters
        if "colors" in filters:
            color_conditions = []
            for color in filters["colors"]:
                color_conditions.append("c.colors LIKE ?")
                params.append(f'%"{color}"%')
            conditions.append(f"({' OR '.join(color_conditions)})")

        # Color identity filters
        if "color_identity" in filters:
            identity_conditions = []
            for color in filters["color_identity"]:
                identity_conditions.append("c.color_identity LIKE ?")
                params.append(f'%"{color}"%')
            conditions.append(f"({' OR '.join(identity_conditions)})")

        # Mana cost filters
        if "cmc" in filters:
            op, value = filters["cmc"]
            conditions.append(f"c.cmc {op} ?")
            params.append(value)

        # Type line search
        if "type" in filters:
            conditions.append("LOWER(c.type_line) LIKE ?")
            params.append(f"%{filters['type']}%")

        # Oracle text search
        if "oracle_text" in filters:
            conditions.append("LOWER(c.oracle_text) LIKE ?")
            params.append(f"%{filters['oracle_text']}%")

        # Set filter
        if "set_code" in filters:
            conditions.append("cp.set_code = ?")
            params.append(filters["set_code"])

        # Rarity filter
        if "rarity" in filters:
            conditions.append("cp.rarity = ?")
            params.append(filters["rarity"])

        # Artist filter
        if "artist" in filters:
            conditions.append("LOWER(cp.artist) LIKE ?")
            params.append(f"%{filters['artist']}%")

        # Power/Toughness/Loyalty filters
        for stat in ["power", "toughness", "loyalty"]:
            if stat in filters:
                op, value = filters[stat]
                # Handle non-numeric values
                conditions.append(
                    f"(c.{stat} IS NOT NULL AND c.{stat} NOT IN ('*', 'X') AND CAST(c.{stat} AS REAL) {op} ?)"
                )
                params.append(value)

        # Format legality
        if "format" in filters:
            format_name = filters["format"]
            conditions.append("json_extract(c.legalities, ?) = 'legal'")
            params.append(f"$.{format_name}")

        # Special "is" filters
        if "is" in filters:
            is_filter = filters["is"]
            if is_filter == "vanilla":
                conditions.append("(c.oracle_text IS NULL OR c.oracle_text = '')")
            elif is_filter == "spell":
                conditions.append(
                    "c.type_line NOT LIKE '%Land%' AND c.type_line NOT LIKE '%Creature%'"
                )
            elif is_filter == "permanent":
                conditions.append(
                    "(c.type_line LIKE '%Land%' OR c.type_line LIKE '%Creature%' OR c.type_line LIKE '%Artifact%' OR c.type_line LIKE '%Enchantment%' OR c.type_line LIKE '%Planeswalker%')"
                )

        # Combine all conditions
        if conditions:
            base_query += " AND " + " AND ".join(conditions)

        # Add ordering
        base_query += " ORDER BY cp.name, cp.set_code, cp.collector_number"

        return base_query, params

    def search(self, query: str, limit: int = 100) -> List[SearchResult]:
        """Perform search and return results"""
        filters = self.parse_search_query(query)
        sql_query, params = self.build_sql_query(filters)

        if limit:
            sql_query += f" LIMIT {limit}"

        cursor = self.conn.execute(sql_query, params)
        rows = cursor.fetchall()

        results = []
        for row in rows:
            result = SearchResult(
                card_id=row["id"],
                name=row["name"],
                mana_cost=row["mana_cost"] or "",
                cmc=row["cmc"] or 0,
                type_line=row["type_line"] or "",
                oracle_text=row["oracle_text"] or "",
                set_code=row["set_code"] or "",
                set_name=row["set_name"] or "",
                rarity=row["rarity"] or "",
                artist=row["artist"] or "",
                image_uris=json.loads(row["image_uris"]) if row["image_uris"] else {},
                colors=json.loads(row["colors"]) if row["colors"] else [],
                color_identity=json.loads(row["color_identity"])
                if row["color_identity"]
                else [],
            )
            results.append(result)

        return results

    def get_random_card(self) -> Optional[SearchResult]:
        """Get a random card"""
        cursor = self.conn.execute("""
            SELECT cp.id, cp.name, cp.mana_cost, c.cmc, c.type_line, c.oracle_text,
                   cp.set_code, cp.set_name, cp.rarity, cp.artist, cp.image_uris,
                   c.colors, c.color_identity
            FROM card_prints cp
            JOIN cards c ON cp.oracle_id = c.oracle_id
            ORDER BY RANDOM()
            LIMIT 1
        """)

        row = cursor.fetchone()
        if row:
            return SearchResult(
                card_id=row["id"],
                name=row["name"],
                mana_cost=row["mana_cost"] or "",
                cmc=row["cmc"] or 0,
                type_line=row["type_line"] or "",
                oracle_text=row["oracle_text"] or "",
                set_code=row["set_code"] or "",
                set_name=row["set_name"] or "",
                rarity=row["rarity"] or "",
                artist=row["artist"] or "",
                image_uris=json.loads(row["image_uris"]) if row["image_uris"] else {},
                colors=json.loads(row["colors"]) if row["colors"] else [],
                color_identity=json.loads(row["color_identity"])
                if row["color_identity"]
                else [],
            )
        return None

    def get_card_by_id(self, card_id: str) -> Optional[SearchResult]:
        """Get specific card by ID"""
        cursor = self.conn.execute(
            """
            SELECT cp.id, cp.name, cp.mana_cost, c.cmc, c.type_line, c.oracle_text,
                   cp.set_code, cp.set_name, cp.rarity, cp.artist, cp.image_uris,
                   c.colors, c.color_identity
            FROM card_prints cp
            JOIN cards c ON cp.oracle_id = c.oracle_id
            WHERE cp.id = ?
        """,
            (card_id,),
        )

        row = cursor.fetchone()
        if row:
            return SearchResult(
                card_id=row["id"],
                name=row["name"],
                mana_cost=row["mana_cost"] or "",
                cmc=row["cmc"] or 0,
                type_line=row["type_line"] or "",
                oracle_text=row["oracle_text"] or "",
                set_code=row["set_code"] or "",
                set_name=row["set_name"] or "",
                rarity=row["rarity"] or "",
                artist=row["artist"] or "",
                image_uris=json.loads(row["image_uris"]) if row["image_uris"] else {},
                colors=json.loads(row["colors"]) if row["colors"] else [],
                color_identity=json.loads(row["color_identity"])
                if row["color_identity"]
                else [],
            )
        return None

    def get_all_printings(self, card_name: str) -> List[SearchResult]:
        """Get all printings of a card"""
        cursor = self.conn.execute(
            """
            SELECT cp.id, cp.name, cp.mana_cost, c.cmc, c.type_line, c.oracle_text,
                   cp.set_code, cp.set_name, cp.rarity, cp.artist, cp.image_uris,
                   c.colors, c.color_identity, cp.released_at
            FROM card_prints cp
            JOIN cards c ON cp.oracle_id = c.oracle_id
            WHERE LOWER(cp.name) = LOWER(?)
            ORDER BY cp.released_at DESC
        """,
            (card_name,),
        )

        rows = cursor.fetchall()
        results = []

        for row in rows:
            result = SearchResult(
                card_id=row["id"],
                name=row["name"],
                mana_cost=row["mana_cost"] or "",
                cmc=row["cmc"] or 0,
                type_line=row["type_line"] or "",
                oracle_text=row["oracle_text"] or "",
                set_code=row["set_code"] or "",
                set_name=row["set_name"] or "",
                rarity=row["rarity"] or "",
                artist=row["artist"] or "",
                image_uris=json.loads(row["image_uris"]) if row["image_uris"] else {},
                colors=json.loads(row["colors"]) if row["colors"] else [],
                color_identity=json.loads(row["color_identity"])
                if row["color_identity"]
                else [],
            )
            results.append(result)

        return results

    def format_result(self, result: SearchResult, show_details: bool = False) -> str:
        """Format search result for display"""
        output = f"**{result.name}** {result.mana_cost}"

        if show_details:
            output += f"\n  Type: {result.type_line}"
            output += f"\n  Set: {result.set_name} ({result.set_code}) - {result.rarity.title()}"
            output += f"\n  Artist: {result.artist}"
            if result.oracle_text:
                output += f"\n  Text: {result.oracle_text}"
            if result.image_uris.get("normal"):
                output += f"\n  Image: {result.image_uris['normal']}"
        else:
            output += f" [{result.set_code}] ({result.rarity[0].upper()})"

        return output

    def close(self):
        """Close database connection"""
        self.conn.close()


def main():
    """Command-line interface for searching"""
    parser = argparse.ArgumentParser(description="Search MTG cards")
    parser.add_argument("query", nargs="*", help="Search query")
    parser.add_argument("--db", default="mtg_complete.db", help="Database path")
    parser.add_argument("--limit", type=int, default=25, help="Result limit")
    parser.add_argument("--details", action="store_true", help="Show detailed results")
    parser.add_argument("--random", action="store_true", help="Get random card")
    parser.add_argument("--printings", help="Get all printings of a card")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")

    args = parser.parse_args()

    # Initialize search engine
    engine = MTGSearchEngine(args.db)

    try:
        if args.random:
            result = engine.get_random_card()
            if result:
                if args.json:
                    print(
                        json.dumps(
                            [
                                {
                                    "id": result.card_id,
                                    "name": result.name,
                                    "mana_cost": result.mana_cost,
                                    "cmc": result.cmc,
                                    "type_line": result.type_line,
                                    "oracle_text": result.oracle_text,
                                    "set_code": result.set_code,
                                    "set_name": result.set_name,
                                    "rarity": result.rarity,
                                    "artist": result.artist,
                                    "image_uris": result.image_uris,
                                    "colors": result.colors,
                                    "color_identity": result.color_identity,
                                }
                            ],
                            indent=2,
                        )
                    )
                else:
                    print(engine.format_result(result, show_details=True))
            else:
                if args.json:
                    print(json.dumps([], indent=2))
                else:
                    print("No cards found in database")

        elif args.printings:
            results = engine.get_all_printings(args.printings)
            if results:
                if args.json:
                    print(
                        json.dumps(
                            [
                                {
                                    "id": result.card_id,
                                    "name": result.name,
                                    "mana_cost": result.mana_cost,
                                    "cmc": result.cmc,
                                    "type_line": result.type_line,
                                    "oracle_text": result.oracle_text,
                                    "set_code": result.set_code,
                                    "set_name": result.set_name,
                                    "rarity": result.rarity,
                                    "artist": result.artist,
                                    "image_uris": result.image_uris,
                                    "colors": result.colors,
                                    "color_identity": result.color_identity,
                                }
                                for result in results
                            ],
                            indent=2,
                        )
                    )
                else:
                    print(f"Found {len(results)} printings of '{args.printings}':")
                    for result in results:
                        print(engine.format_result(result, show_details=args.details))
            else:
                if args.json:
                    print(json.dumps([], indent=2))
                else:
                    print(f"No printings found for '{args.printings}'")

        elif args.query:
            query = " ".join(args.query)
            results = engine.search(query, limit=args.limit)

            if args.json:
                print(
                    json.dumps(
                        [
                            {
                                "id": result.card_id,
                                "name": result.name,
                                "mana_cost": result.mana_cost,
                                "cmc": result.cmc,
                                "type_line": result.type_line,
                                "oracle_text": result.oracle_text,
                                "set_code": result.set_code,
                                "set_name": result.set_name,
                                "rarity": result.rarity,
                                "artist": result.artist,
                                "image_uris": result.image_uris,
                                "colors": result.colors,
                                "color_identity": result.color_identity,
                            }
                            for result in results
                        ],
                        indent=2,
                    )
                )
            else:
                if results:
                    print(f"Found {len(results)} results for '{query}':")
                    for result in results:
                        print(engine.format_result(result, show_details=args.details))
                else:
                    print(f"No results found for '{query}'")

        else:
            # Interactive mode
            print("MTG Card Search - Enter queries or 'quit' to exit")
            print("Examples:")
            print("  Lightning Bolt")
            print("  c:red cmc:1")
            print("  t:creature pow>=4")
            print('  artist:"Rebecca Guay"')
            print()

            while True:
                try:
                    query = input("Search: ").strip()
                    if query.lower() in ["quit", "exit", "q"]:
                        break

                    if not query:
                        continue

                    results = engine.search(query, limit=args.limit)

                    if results:
                        print(f"Found {len(results)} results:")
                        for result in results[:10]:  # Show first 10
                            print(engine.format_result(result))
                        if len(results) > 10:
                            print(f"... and {len(results) - 10} more")
                    else:
                        print("No results found")

                    print()

                except KeyboardInterrupt:
                    break

    finally:
        engine.close()


if __name__ == "__main__":
    main()
