#!/usr/bin/env node
/**
 * MTG Card Scanner Backend Server
 * Local-only processing with no network dependencies during scanning
 */

const express = require('express');
const multer = require('multer');
const cors = require('cors');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const sqlite3 = require('sqlite3').verbose();
const sharp = require('sharp');
const { v4: uuidv4 } = require('uuid');

const app = express();
const PORT = process.env.PORT || 3000;

// Middleware
app.use(cors());
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ limit: '50mb', extended: true }));

// Create uploads directory
const uploadsDir = path.join(__dirname, 'uploads');
if (!fs.existsSync(uploadsDir)) {
    fs.mkdirSync(uploadsDir, { recursive: true });
}

// Multer configuration for file uploads
const storage = multer.diskStorage({
    destination: (req, file, cb) => {
        cb(null, uploadsDir);
    },
    filename: (req, file, cb) => {
        const uniqueName = `${uuidv4()}-${Date.now()}.jpg`;
        cb(null, uniqueName);
    }
});

const upload = multer({
    storage: storage,
    limits: {
        fileSize: 10 * 1024 * 1024 // 10MB limit
    },
    fileFilter: (req, file, cb) => {
        // Accept only image files
        if (file.mimetype.startsWith('image/')) {
            cb(null, true);
        } else {
            cb(new Error('Only image files are allowed'), false);
        }
    }
});

// Database path
const DB_PATH = path.join(__dirname, '../database/mtg_cards.db');
const CV_SCANNER_PATH = path.join(__dirname, '../cv-engine/card_scanner.py');

/**
 * Health check endpoint
 */
app.get('/health', (req, res) => {
    console.log('🩺 Health check requested');
    
    const health = {
        status: 'OK',
        timestamp: new Date().toISOString(),
        database_ready: fs.existsSync(DB_PATH),
        cv_engine_ready: fs.existsSync(CV_SCANNER_PATH),
        uploads_dir: fs.existsSync(uploadsDir)
    };
    
    // Check database stats
    if (health.database_ready) {
        try {
            const stats = fs.statSync(DB_PATH);
            health.database_size_mb = Math.round(stats.size / (1024 * 1024));
        } catch (error) {
            health.database_size_mb = 0;
        }
    }
    
    console.log('✅ Health check completed:', health);
    res.json(health);
});

/**
 * Database statistics endpoint
 */
app.get('/database/stats', (req, res) => {
    console.log('📊 Database stats requested');
    
    if (!fs.existsSync(DB_PATH)) {
        return res.status(404).json({
            error: 'Database not found',
            message: 'Run the database sync first: cd ../database && python scryfall_sync.py'
        });
    }
    
    const db = new sqlite3.Database(DB_PATH, sqlite3.OPEN_READONLY);
    
    const queries = [
        { name: 'total_cards', sql: 'SELECT COUNT(*) as count FROM cards' },
        { name: 'total_sets', sql: 'SELECT COUNT(*) as count FROM sets' },
        { name: 'cards_with_hashes', sql: 'SELECT COUNT(*) as count FROM visual_features WHERE phash IS NOT NULL' },
        { name: 'unique_sets_in_cards', sql: 'SELECT COUNT(DISTINCT set_code) as count FROM cards' }
    ];
    
    const stats = {};
    let completed = 0;
    
    queries.forEach(query => {
        db.get(query.sql, (err, row) => {
            if (err) {
                console.error(`Error in ${query.name}:`, err);
                stats[query.name] = 0;
            } else {
                stats[query.name] = row.count;
            }
            
            completed++;
            if (completed === queries.length) {
                // Calculate additional stats
                stats.hash_completion_percentage = stats.total_cards > 0 
                    ? Math.round((stats.cards_with_hashes / stats.total_cards) * 100)
                    : 0;
                
                stats.database_size_mb = Math.round(fs.statSync(DB_PATH).size / (1024 * 1024));
                
                console.log('✅ Database stats:', stats);
                res.json(stats);
                db.close();
            }
        });
    });
});

/**
 * Preprocess uploaded image
 */
async function preprocessImage(imagePath) {
    try {
        const metadata = await sharp(imagePath).metadata();
        console.log(`📷 Image metadata: ${metadata.width}x${metadata.height}, format: ${metadata.format}`);
        
        // Resize if too large (for performance)
        const maxDimension = 1500;
        if (metadata.width > maxDimension || metadata.height > maxDimension) {
            const outputPath = imagePath.replace('.jpg', '_resized.jpg');
            
            await sharp(imagePath)
                .resize(maxDimension, maxDimension, {
                    fit: 'inside',
                    withoutEnlargement: true
                })
                .jpeg({ quality: 90 })
                .toFile(outputPath);
            
            console.log(`📏 Resized image saved to: ${outputPath}`);
            return outputPath;
        }
        
        return imagePath;
        
    } catch (error) {
        console.error('❌ Image preprocessing failed:', error);
        return imagePath; // Return original path if preprocessing fails
    }
}

/**
 * Run Python CV scanner
 */
function runCVScanner(imagePath, options = {}) {
    return new Promise((resolve, reject) => {
        const args = [
            CV_SCANNER_PATH,
            imagePath,
            '--db-path', DB_PATH,
            '--json',  // Request JSON output for API integration
            '--detector', 'proven',  // Use proven detector for better accuracy
            '--ocr', 'improved'  // Use improved OCR for better title extraction
        ];
        
        if (options.output) {
            args.push('--output', options.output);
        }
        
        console.log('🐍 Starting Python CV scanner:', args.join(' '));
        
        const pythonProcess = spawn('python3', args, {
            cwd: path.dirname(CV_SCANNER_PATH)
        });
        
        let stdout = '';
        let stderr = '';
        
        pythonProcess.stdout.on('data', (data) => {
            const output = data.toString();
            stdout += output;
            console.log('CV:', output.trim());
        });
        
        pythonProcess.stderr.on('data', (data) => {
            const error = data.toString();
            stderr += error;
            console.error('CV Error:', error.trim());
        });
        
        pythonProcess.on('close', (code) => {
            console.log(`🐍 Python process exited with code: ${code}`);
            
            if (code === 0) {
                try {
                    // Parse JSON output - try parsing the entire stdout as JSON first
                    let jsonOutput = null;
                    
                    try {
                        // Try parsing the complete stdout as JSON (multi-line)
                        jsonOutput = JSON.parse(stdout.trim());
                    } catch (e) {
                        // If that fails, look for JSON line by line (fallback)
                        const lines = stdout.split('\n');
                        for (const line of lines) {
                            try {
                                if (line.trim().startsWith('{')) {
                                    jsonOutput = JSON.parse(line.trim());
                                    break;
                                }
                            } catch (e) {
                                // Not JSON, continue
                            }
                        }
                    }
                    
                    if (jsonOutput) {
                        resolve(jsonOutput);
                    } else {
                        // If no JSON found, create a response from text output
                        resolve({
                            success: true,
                            message: 'CV scanner completed',
                            stdout: stdout,
                            processing_method: 'cv_engine'
                        });
                    }
                } catch (parseError) {
                    console.error('❌ Failed to parse CV scanner output:', parseError);
                    reject(new Error(`Failed to parse scanner output: ${parseError.message}`));
                }
            } else {
                reject(new Error(`CV scanner failed with code ${code}: ${stderr}`));
            }
        });
        
        pythonProcess.on('error', (error) => {
            console.error('❌ Failed to start Python process:', error);
            reject(new Error(`Failed to start CV scanner: ${error.message}`));
        });
        
        // Set timeout to prevent hanging
        setTimeout(() => {
            pythonProcess.kill('SIGTERM');
            reject(new Error('CV scanner timeout (120s)'));
        }, 120000);
    });
}

/**
 * Main card scanning endpoint
 */
app.post('/scan', upload.single('image'), async (req, res) => {
    const startTime = Date.now();
    console.log(`\n🚀 === CARD SCAN REQUEST === ${new Date().toISOString()}`);
    
    try {
        if (!req.file) {
            console.log('❌ No image file provided');
            return res.status(400).json({
                success: false,
                error: 'No image file provided'
            });
        }
        
        console.log(`📁 Processing: ${req.file.originalname} (${Math.round(req.file.size / 1024)}KB)`);
        console.log(`📍 Saved to: ${req.file.path}`);
        
        // Check if database and CV engine are ready
        if (!fs.existsSync(DB_PATH)) {
            throw new Error('Database not found. Run: cd ../database && python scryfall_sync.py');
        }
        
        if (!fs.existsSync(CV_SCANNER_PATH)) {
            throw new Error('CV scanner not found. Check cv-engine directory.');
        }
        
        // Preprocess image
        const processedImagePath = await preprocessImage(req.file.path);
        
        // Run CV scanner
        console.log('🔍 Starting card identification...');
        const scanResults = await runCVScanner(processedImagePath);
        
        // Clean up temporary files
        try {
            if (fs.existsSync(req.file.path)) {
                fs.unlinkSync(req.file.path);
            }
            if (processedImagePath !== req.file.path && fs.existsSync(processedImagePath)) {
                fs.unlinkSync(processedImagePath);
            }
        } catch (cleanupError) {
            console.warn('⚠️ File cleanup failed:', cleanupError.message);
        }
        
        // Format response
        const response = {
            success: scanResults.success || false,
            cards_detected: scanResults.cards_detected || 0,
            cards_identified: scanResults.cards_identified || 0,
            cards: scanResults.cards || [],
            processing_time: Date.now() - startTime,
            scan_method: 'local_cv_engine',
            ...scanResults
        };
        
        console.log(`✅ Scan completed in ${response.processing_time}ms`);
        console.log(`📊 Results: ${response.cards_detected} detected, ${response.cards_identified} identified`);
        
        res.json(response);
        
    } catch (error) {
        console.error('❌ Scan failed:', error);
        
        // Clean up files on error
        if (req.file && fs.existsSync(req.file.path)) {
            try {
                fs.unlinkSync(req.file.path);
            } catch (cleanupError) {
                console.warn('⚠️ Error cleanup failed:', cleanupError.message);
            }
        }
        
        res.status(500).json({
            success: false,
            error: error.message,
            processing_time: Date.now() - startTime
        });
    }
});

/**
 * Card search endpoint
 */
app.post('/search', (req, res) => {
    console.log('🔍 Card search requested');
    
    const { query, limit = 20 } = req.body;
    
    if (!query) {
        return res.status(400).json({
            success: false,
            error: 'Search query is required'
        });
    }
    
    if (!fs.existsSync(DB_PATH)) {
        return res.status(404).json({
            success: false,
            error: 'Database not found'
        });
    }
    
    const db = new sqlite3.Database(DB_PATH, sqlite3.OPEN_READONLY);
    
    const searchQuery = `
        SELECT 
            id, name, set_code, collector_number, mana_cost, type_line,
            oracle_text, rarity, artist, image_uris, colors, color_identity
        FROM cards 
        WHERE name LIKE ? OR oracle_text LIKE ?
        ORDER BY 
            CASE 
                WHEN name LIKE ? THEN 1
                WHEN name LIKE ? THEN 2
                ELSE 3
            END,
            name
        LIMIT ?
    `;
    
    const searchPattern = `%${query}%`;
    const exactPattern = query;
    const startsWithPattern = `${query}%`;
    
    db.all(searchQuery, [searchPattern, searchPattern, exactPattern, startsWithPattern, limit], (err, rows) => {
        if (err) {
            console.error('❌ Search query failed:', err);
            res.status(500).json({
                success: false,
                error: 'Database search failed'
            });
        } else {
            const results = rows.map(row => ({
                card_id: row.id,
                name: row.name,
                set_code: row.set_code,
                collector_number: row.collector_number,
                mana_cost: row.mana_cost || '',
                type_line: row.type_line || '',
                oracle_text: row.oracle_text || '',
                rarity: row.rarity || '',
                artist: row.artist || '',
                image_uris: row.image_uris ? JSON.parse(row.image_uris) : {},
                colors: row.colors ? JSON.parse(row.colors) : [],
                color_identity: row.color_identity ? JSON.parse(row.color_identity) : []
            }));
            
            console.log(`✅ Search completed: ${results.length} results for "${query}"`);
            
            res.json({
                success: true,
                query: query,
                results: results,
                total_found: results.length
            });
        }
        
        db.close();
    });
});

/**
 * Error handling middleware
 */
app.use((error, req, res, next) => {
    console.error('❌ Unhandled error:', error);
    
    if (error instanceof multer.MulterError) {
        if (error.code === 'LIMIT_FILE_SIZE') {
            return res.status(400).json({
                success: false,
                error: 'File too large (max 10MB)'
            });
        }
    }
    
    res.status(500).json({
        success: false,
        error: 'Internal server error'
    });
});

/**
 * 404 handler
 */
app.use((req, res) => {
    res.status(404).json({
        success: false,
        error: 'Endpoint not found'
    });
});

/**
 * Start server
 */
app.listen(PORT, '0.0.0.0', () => {
    console.log('\n🤖 === MTG CARD SCANNER BACKEND ===');
    console.log(`🚀 Server running on port ${PORT}`);
    console.log(`🔗 Health check: http://localhost:${PORT}/health`);
    console.log(`📊 Database stats: http://localhost:${PORT}/database/stats`);
    console.log(`📱 Scan endpoint: POST http://localhost:${PORT}/scan`);
    console.log(`🔍 Search endpoint: POST http://localhost:${PORT}/search`);
    
    // Check system readiness
    console.log('\n🔧 System Check:');
    console.log(`📁 Database: ${fs.existsSync(DB_PATH) ? '✅' : '❌'} ${DB_PATH}`);
    console.log(`🐍 CV Engine: ${fs.existsSync(CV_SCANNER_PATH) ? '✅' : '❌'} ${CV_SCANNER_PATH}`);
    console.log(`📂 Uploads: ${fs.existsSync(uploadsDir) ? '✅' : '❌'} ${uploadsDir}`);
    
    if (!fs.existsSync(DB_PATH)) {
        console.log('\n⚠️ Database not found! Run: cd ../database && python scryfall_sync.py');
    }
    
    if (!fs.existsSync(CV_SCANNER_PATH)) {
        console.log('\n⚠️ CV Engine not found! Check cv-engine directory.');
    }
    
    console.log('\n🎉 Ready to scan MTG cards! 🃏\n');
});

// Graceful shutdown
process.on('SIGINT', () => {
    console.log('\n👋 Shutting down gracefully...');
    process.exit(0);
});

process.on('SIGTERM', () => {
    console.log('\n👋 Received SIGTERM, shutting down...');
    process.exit(0);
});