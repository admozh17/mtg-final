#!/bin/bash

# MTG Database Update Script
# This script updates the local MTG database with the latest data from Scryfall API

# Parse command line arguments
FORCE_REBUILD=false
while [[ $# -gt 0 ]]; do
    case $1 in
        --force-rebuild)
            FORCE_REBUILD=true
            shift
            ;;
        --help|-h)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --force-rebuild    Completely remove existing database and rebuild from scratch"
            echo "  --help, -h         Show this help message"
            echo ""
            echo "Examples:"
            echo "  $0                 # Update existing database (incremental)"
            echo "  $0 --force-rebuild # Remove database and rebuild completely"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

echo "🔄 === MTG DATABASE UPDATE SCRIPT ==="
echo "📅 Started at: $(date)"
echo ""

# Check if Python 3 is available
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed or not in PATH"
    exit 1
fi

# Check if required Python packages are installed
echo "🔍 Checking Python dependencies..."
python3 -c "import sqlite3, requests, cv2, numpy, PIL, imagehash" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "❌ Missing required Python packages. Please install:"
    echo "   pip3 install opencv-python numpy pillow imagehash requests"
    exit 1
fi

echo "✅ Python dependencies are available"

# Navigate to the code_to_integrate directory
cd "$(dirname "$0")/code_to_integrate"

echo ""
echo "📊 === DATABASE UPDATE PROCESS ==="

# Check if database exists
if [ -f "mtg_complete.db" ]; then
    echo "📁 Found existing database: $(du -h mtg_complete.db | cut -f1)"
    
    if [ "$FORCE_REBUILD" = true ]; then
        echo "🗑️ Force rebuild requested - removing existing database..."
        rm -f mtg_complete.db
        echo "✅ Existing database removed"
        echo "📁 No existing database found. Will create new one."
    else
        # Get current database stats
        echo "📈 Current database statistics:"
        python3 mtg_scanner_cli.py --stats 2>/dev/null | grep -E "(Total cards|Processed cards)" || echo "   Could not retrieve stats"
        echo ""
        echo "💡 To completely rebuild the database, use: $0 --force-rebuild"
    fi
else
    echo "📁 No existing database found. Will create new one."
fi

echo ""
echo "🔄 Starting database update..."

# Run the scraper to update the database
if [ "$FORCE_REBUILD" = true ]; then
    echo "🚀 Force rebuilding database from scratch..."
    python3 mtg_scraper.py --update --force-rebuild
else
    echo "🔄 Updating existing database..."
    python3 mtg_scraper.py --update
fi

if [ $? -eq 0 ]; then
    echo ""
    echo "✅ Database update completed successfully!"
    
    # Show updated statistics
    echo ""
    echo "📊 Updated database statistics:"
    python3 mtg_scanner_cli.py --stats 2>/dev/null | grep -E "(Total cards|Processed cards)" || echo "   Could not retrieve stats"
    
    echo ""
    echo "🎉 Database update finished at: $(date)"
else
    echo ""
    echo "❌ Database update failed!"
    echo "📝 Check the logs above for error details."
    exit 1
fi

echo ""
echo "💡 Next steps:"
echo "   1. The database is now updated with the latest MTG card data"
echo "   2. You can start the scanner server with: cd api && npm run start:database"
echo "   3. The app will now use the local database instead of API calls"
echo ""
echo "🔗 For more information, see the DATABASE_INTEGRATION.md file" 