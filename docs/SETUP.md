# MTG Card Scanner - Setup Guide

Complete setup instructions for the MTG Card Scanner system.

## System Requirements

- **Python 3.8+** with pip
- **Node.js 16+** with npm
- **React Native development environment** (Expo CLI)
- **Tesseract OCR** binary
- **At least 2GB free disk space** (for card database and images)

## Quick Start

### 1. Database Setup (Required First)

```bash
# Navigate to database directory
cd database

# Install Python dependencies
pip install -r requirements.txt

# Download complete Scryfall database (~50,000 cards)
python scryfall_sync.py

# Pre-compute perceptual hashes (this may take 30-60 minutes)
python hash_calculator.py
```

Expected output:
```
✅ Scryfall synchronization completed successfully!
✅ Hash calculation completed successfully!
Final Statistics:
Total cards: 50,247
Cards with hashes: 50,247
Completion: 100.0%
```

### 2. Computer Vision Engine Setup

```bash
# Navigate to CV engine directory
cd ../cv-engine

# Install Python dependencies (including OpenCV and Tesseract)
pip install -r requirements.txt

# Install Tesseract binary (platform-specific)
# macOS:
brew install tesseract

# Ubuntu/Debian:
sudo apt-get install tesseract-ocr

# Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki

# Test the CV engine
python card_scanner.py test_image.jpg
```

### 3. Backend Server Setup

```bash
# Navigate to backend directory
cd ../backend

# Install Node.js dependencies
npm install

# Start the server
npm start
```

Expected output:
```
🤖 === MTG CARD SCANNER BACKEND ===
🚀 Server running on port 3000
📁 Database: ✅
🐍 CV Engine: ✅
📂 Uploads: ✅
🎉 Ready to scan MTG cards! 🃏
```

### 4. Mobile App Setup

```bash
# Navigate to mobile app directory
cd ../mobile-app

# Install dependencies
npm install

# Install Expo CLI globally (if not already installed)
npm install -g @expo/cli

# Start the development server
npx expo start
```

## Detailed Setup Instructions

### Database Layer

The database layer downloads and processes the complete Scryfall card database:

1. **Scryfall Sync** (`scryfall_sync.py`):
   - Downloads ~50,000 unique MTG cards
   - Creates SQLite database with optimized schema
   - Stores card metadata, images URLs, and set information
   - Takes ~5-10 minutes depending on internet speed

2. **Hash Calculator** (`hash_calculator.py`):
   - Downloads card images and computes perceptual hashes
   - Calculates multiple hash types (pHash, dHash, aHash, wHash)
   - Processes images in parallel for performance
   - Takes ~30-60 minutes for complete database

### Computer Vision Engine

The CV engine provides the core card identification logic:

1. **Card Detection** (`card_detector.py`):
   - Uses OpenCV for contour detection and segmentation
   - Applies perspective correction for angled cards
   - Handles multiple cards in single image

2. **OCR Processing** (`ocr_processor.py`):
   - Uses Tesseract for text extraction
   - Focuses on set codes and collector numbers
   - Primary identification method for clear images

3. **Hash Matching** (`hash_matcher.py`):
   - Compares against pre-computed card hashes
   - Uses multiple hash types for robustness
   - Includes SSIM refinement for final verification

4. **Main Scanner** (`card_scanner.py`):
   - Orchestrates the complete scanning pipeline
   - OCR-first approach with hash fallback
   - Returns structured JSON results

### Backend API

The Express.js backend provides local processing:

- **Local Processing**: No network calls during scanning
- **File Upload**: Handles image uploads via multipart/form-data
- **CV Integration**: Spawns Python processes for image analysis
- **Database Queries**: Direct SQLite access for metadata
- **Error Handling**: Comprehensive error reporting

### Mobile Application

React Native app with Expo:

- **Camera Integration**: Native camera access
- **Gallery Import**: Photo library integration
- **Offline Capable**: Works without internet after setup
- **Real-time Results**: Immediate feedback with confidence scores

## Configuration

### Backend URL Configuration

Update the IP address in `mobile-app/App.js`:

```javascript
const getBackendUrl = () => {
  // ... existing code ...
  
  // Update this with your computer's IP address
  return 'http://YOUR_COMPUTER_IP:3000';
};
```

Find your computer's IP:
```bash
# macOS/Linux
ifconfig | grep inet

# Windows
ipconfig
```

### Tesseract Configuration

The OCR processor is configured for MTG-specific text extraction:

```python
# In cv-engine/ocr_processor.py
self.tesseract_config = '--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/•·'
```

## Testing

### Database Testing

```bash
cd database
python -c "
import sqlite3
conn = sqlite3.connect('mtg_cards.db')
cursor = conn.cursor()
cursor.execute('SELECT COUNT(*) FROM cards')
print(f'Cards in database: {cursor.fetchone()[0]}')
cursor.execute('SELECT COUNT(*) FROM visual_features WHERE phash IS NOT NULL')
print(f'Cards with hashes: {cursor.fetchone()[0]}')
"
```

### CV Engine Testing

```bash
cd cv-engine
# Test with a sample card image
python card_scanner.py sample_card.jpg --verbose
```

### Backend Testing

```bash
# Test health endpoint
curl http://localhost:3000/health

# Test database stats
curl http://localhost:3000/database/stats

# Test card search
curl -X POST http://localhost:3000/search \
  -H "Content-Type: application/json" \
  -d '{"query": "Lightning Bolt"}'
```

### Mobile App Testing

1. Start the backend server
2. Start the Expo development server
3. Open app on device/simulator
4. Check backend status indicator (should be green "ONLINE")
5. Take photo or select image
6. Tap "Scan Card" and verify results

## Troubleshooting

### Common Issues

1. **"Database not found"**:
   - Run `cd database && python scryfall_sync.py`
   - Verify `database/mtg_cards.db` exists

2. **"CV scanner not found"**:
   - Check Python dependencies: `pip install -r cv-engine/requirements.txt`
   - Verify Tesseract installation: `tesseract --version`

3. **"Backend offline" in mobile app**:
   - Verify backend server is running
   - Check IP address in mobile app configuration
   - Ensure device and computer are on same WiFi network

4. **OCR not working**:
   - Install Tesseract binary (not just Python package)
   - Check Tesseract path in system PATH
   - Verify language data is installed

5. **Hash matching slow/inaccurate**:
   - Run hash calculator to completion
   - Check database has visual features populated
   - Consider adjusting hash distance thresholds

### Performance Optimization

1. **Faster Hash Calculation**:
   ```bash
   # Use more workers (default is 4)
   python hash_calculator.py --workers 8
   ```

2. **Reduce Database Size**:
   ```python
   # In scryfall_sync.py, filter by specific sets
   # This is more advanced - modify the card filtering logic
   ```

3. **Mobile App Performance**:
   ```javascript
   // In mobile-app/App.js, reduce image quality
   quality: 0.6, // Instead of 0.8
   ```

## Production Deployment

For production use:

1. **Security**: Remove development CORS settings
2. **Database**: Use PostgreSQL instead of SQLite for better performance
3. **Scaling**: Deploy backend with PM2 or Docker
4. **Monitoring**: Add logging and health monitoring
5. **Mobile**: Build production APK/IPA with `expo build`

## Success Criteria Verification

✅ **Complete Database**: ~50,000 cards from all MTG sets  
✅ **OCR Identification**: Set codes and collector numbers extracted  
✅ **Hash Fallback**: Perceptual hash matching for unclear images  
✅ **Offline Operation**: Works without internet after setup  
✅ **Multi-card Detection**: Handles multiple cards per image  
✅ **Mobile Integration**: Native camera and gallery access  
✅ **Fast Response**: Sub-second identification for most cards  

## Next Steps

After successful setup:

1. Test with various card conditions (damaged, rotated, multiple cards)
2. Customize OCR settings for better accuracy
3. Add more card sets or languages as needed
4. Integrate with collection management features
5. Deploy to production environment

The system is now ready for comprehensive MTG card scanning! 🃏