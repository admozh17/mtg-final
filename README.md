# MTG Card Scanner

A React Native mobile app that uses AI to scan and identify Magic: The Gathering cards. The app takes a photo of a card and uses Anthropic's Claude AI to extract card information, then searches the Scryfall API to find the exact card.

## Features

- 📱 **Mobile App**: Built with React Native and Expo
- 🤖 **AI-Powered Analysis**: Uses Claude AI to analyze card images directly
- 🎯 **Precise Card Identification**: Extracts title, mana cost, type, oracle text, and more
- 🔍 **Multiple Search Strategies**: Uses various search methods to find cards
- 📊 **Detailed Results**: Shows card information, images, and search attempts

## Tech Stack

### Frontend
- React Native
- Expo SDK 53
- Expo Image Picker

### Backend
- Node.js
- Express.js
- Anthropic Claude AI API
- Scryfall API

## Setup

### Prerequisites
- Node.js (v18 or higher)
- npm or yarn
- Expo CLI
- Anthropic API key

### Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd mtg-card-scanner
   ```

2. **Install frontend dependencies**
   ```bash
   npm install
   ```

3. **Install backend dependencies**
   ```bash
   cd api
   npm install
   ```

4. **Set up your API key**
   - Create a `.env` file in the `api` directory
   - Add your Anthropic API key:
     ```
     ANTHROPIC_API_KEY=your_api_key_here
     ```

5. **Start the backend server**
   ```bash
   cd api
   npm start
   ```
   The server will run on `http://localhost:4000`

6. **Start the frontend**
   ```bash
   npm start
   ```
   This will start the Expo development server

7. **Run on device**
   - Install Expo Go on your mobile device
   - Scan the QR code from the terminal
   - Make sure your device is on the same network as your computer

## Usage

1. **Take a Photo**: Use the "Take Photo" button to capture a card image
2. **Select from Gallery**: Use "Pick from Gallery" to choose an existing image
3. **Scan Card**: Tap "Scan Card" to analyze the image
4. **View Results**: See the identified card with all its details

## How It Works

1. **Image Capture**: User takes or selects a photo of a Magic card
2. **AI Analysis**: Claude AI analyzes the image and extracts structured data:
   - Card title
   - Mana cost
   - Type line
   - Oracle text
   - Power/toughness
   - Colors
   - Converted mana cost
3. **Search Strategies**: The app tries multiple search methods:
   - Title fuzzy search
   - Title + mana cost search
   - Title + type search
   - Type line + mana cost search
   - Oracle text keywords search
   - Power/toughness search
   - Colors search
4. **Results**: Displays the found card with all information from Scryfall

## API Endpoints

- `POST /scan` - Analyze a card image
- `GET /health` - Health check endpoint

## Configuration

### Network Setup
If testing on a real device, update the IP address in `App.js`:
```javascript
const aiResponse = await fetch('http://YOUR_COMPUTER_IP:4000/scan', {
```

### API Keys
The app uses Anthropic's Claude API for image analysis. Make sure to:
- Get an API key from [Anthropic](https://console.anthropic.com/)
- Add it to your `.env` file
- Never commit API keys to version control

## Project Structure

```
mtg-card-scanner/
├── App.js                 # Main React Native app
├── package.json           # Frontend dependencies
├── babel.config.js        # Babel configuration
├── api/
│   ├── index.js          # Backend server
│   ├── package.json      # Backend dependencies
│   └── .env              # Environment variables (create this)
├── README.md             # This file
└── .gitignore           # Git ignore rules
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

This project is licensed under the MIT License.

## Acknowledgments

- [Scryfall](https://scryfall.com/) for the Magic: The Gathering card database
- [Anthropic](https://anthropic.com/) for Claude AI
- [Expo](https://expo.dev/) for the React Native development platform
