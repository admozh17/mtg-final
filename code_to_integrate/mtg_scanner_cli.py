#!/usr/bin/env python3
"""
MTG Scanner CLI Wrapper
Command-line interface for the MTG card scanner system
"""

import sys
import json
import argparse
from mtg_scanner_matcher import MTGScannerAPI


def main():
    parser = argparse.ArgumentParser(description="MTG Card Scanner CLI")
    parser.add_argument("--scan-file", help="Scan an image file")
    parser.add_argument("--scan-url", help="Scan an image from URL")
    parser.add_argument("--search-name", help="Search for a card by name")
    parser.add_argument(
        "--max-results", type=int, default=10, help="Maximum number of results"
    )
    parser.add_argument("--stats", action="store_true", help="Get database statistics")
    parser.add_argument("--update", action="store_true", help="Update the database")

    args = parser.parse_args()

    # Initialize the scanner API
    scanner = MTGScannerAPI()

    try:
        if args.scan_file:
            # Scan an image file
            result = scanner.scan_image_file(args.scan_file, args.max_results)
            print(json.dumps(result, indent=2))

        elif args.scan_url:
            # Scan an image from URL
            result = scanner.scan_image_url(args.scan_url, args.max_results)
            print(json.dumps(result, indent=2))

        elif args.search_name:
            # Search by card name
            result = scanner.search_by_name(args.search_name, args.max_results)
            print(json.dumps(result, indent=2))

        elif args.stats:
            # Get database statistics
            result = scanner.get_stats()
            print(json.dumps(result, indent=2))

        elif args.update:
            # Update database (this would need to be implemented)
            print(
                json.dumps(
                    {
                        "success": False,
                        "error": "Database update not implemented in CLI",
                    },
                    indent=2,
                )
            )

        else:
            print(
                json.dumps(
                    {
                        "success": False,
                        "error": "No action specified. Use --help for usage information.",
                    },
                    indent=2,
                )
            )

    except Exception as e:
        print(json.dumps({"success": False, "error": str(e)}, indent=2))
    finally:
        scanner.close()


if __name__ == "__main__":
    main()
