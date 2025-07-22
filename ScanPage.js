import React, { useState } from 'react';
import { 
  Button, 
  Image, 
  ScrollView, 
  StyleSheet, 
  Text, 
  View, 
  Alert 
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';

export default function ScanPage() {
  const [img, setImg] = useState(null);
  const [json, setJson] = useState(null);
  const [loading, setLoading] = useState(false);

  const pickImage = async () => {
    const { status } = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (status !== 'granted') {
      Alert.alert('Permission needed', 'We need camera roll permissions!');
      return;
    }
    const res = await ImagePicker.launchImageLibraryAsync({ 
      quality: 0.7, 
      allowsEditing: true, 
      aspect: [4, 3] 
    });
    if (!res.canceled) setImg(res.assets[0].uri);
  };

  const takePhoto = async () => {
    const { status } = await ImagePicker.requestCameraPermissionsAsync();
    if (status !== 'granted') {
      Alert.alert('Permission needed', 'We need camera permissions!');
      return;
    }
    const res = await ImagePicker.launchCameraAsync({ 
      quality: 0.7, 
      allowsEditing: true, 
      aspect: [4, 3] 
    });
    if (!res.canceled) setImg(res.assets[0].uri);
  };

  const scanCard = async () => {
    if (!img) return;
    setLoading(true);
    const startTime = Date.now();
    
    // Initialize variables for both database and AI analysis paths
    let components = null;
    let searchAttempts = [];
    let bestCard = null;
    let validResults = [];
    
    try {
      console.log(`\n🚀 === CARD SCAN STARTED === ${new Date().toISOString()}`);
      
      const formData = new FormData();
      formData.append('card', {
        uri: img,
        type: 'image/jpeg',
        name: 'card.jpg',
      });

      console.log(`📤 Sending image to backend... ${Date.now() - startTime}ms`);
      // Use your computer's LAN IP if testing on a real device!
      const aiResponse = await fetch('http://192.168.1.9:4000/scan', {
        method: 'POST',
        body: formData,
        headers: { 'Content-Type': 'multipart/form-data' },
      });

      if (!aiResponse.ok) throw new Error('Backend analysis failed');
      const aiData = await aiResponse.json();
      
      console.log(`✅ Backend analysis completed: ${Date.now() - startTime}ms`);
      console.log('Response source:', aiData.source);
      console.log('Full response:', JSON.stringify(aiData, null, 2));
      
      // Validate response structure
      if (!aiData.success) {
        throw new Error(aiData.error || 'Backend analysis failed');
      }
      
      // Handle database results (direct matches)
      if (aiData.source === 'database' && aiData.matches && aiData.matches.length > 0) {
        console.log(`🎯 Database found ${aiData.matches_found} direct matches`);
        
        // Use the best database match
        const bestMatch = aiData.matches[0];
        bestCard = bestMatch; // Set bestCard for consistency
        console.log(`🏆 Best database match: ${bestMatch.name} (confidence: ${bestMatch.confidence})`);
        
        // Set the result directly from database
        setJson({
          name: bestMatch.name,
          mana_cost: bestMatch.mana_cost || '',
          type_line: bestMatch.type_line || '',
          oracle_text: bestMatch.oracle_text || '',
          colors: bestMatch.colors || '',
          color_identity: bestMatch.color_identity || '',
          set_name: bestMatch.set_name || '',
          collector_number: bestMatch.collector_number || '',
          rarity: bestMatch.rarity || '',
          artist: bestMatch.artist || '',
          image_uris: bestMatch.image_uris || {},
          source: 'database',
          confidence: bestMatch.confidence,
          match_type: bestMatch.match_type,
          scan_time: aiData.scan_time,
          scanned_image: img
        });
        
        console.log(`🎉 === DATABASE SCAN COMPLETED === Total time: ${Date.now() - startTime}ms`);
        return;
      }
      
      // Handle AI analysis results (need to search database)
      if (aiData.source === 'ai_analysis') {
        console.log('🤖 === ENTERING AI ANALYSIS PATH ===');
        components = aiData.components;
        const cardType = aiData.card_type;
        
        console.log('AI Parsed components:', components);
        console.log('Card type:', cardType);
        
        // Continue with the existing search logic for AI analysis results
        console.log(`\n🔍 === SCRYFALL API SEARCH STRATEGIES === ${Date.now() - startTime}ms`);
        
        // Try multiple targeted search strategies using AI-parsed components
        let card = null;
        searchAttempts = [];
        
        console.log('📋 Using Claude AI parsed components for targeted searches');
        
        // Strategy 1: Use AI-extracted title with fuzzy search (most accurate)
        if (components.title && components.title.length >= 3) {
          const cleanTitle = components.title
            .replace(/[^\w\s]/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
          
          searchAttempts.push({
            strategy: 'AI Title fuzzy search',
            query: cleanTitle,
            url: `https://api.scryfall.com/cards/named?fuzzy=${encodeURIComponent(cleanTitle)}`
          });
        }
        
        // Strategy 2: Use title + mana cost for precise matching
        if (components.title && components.title.length >= 3 && components.mana_cost) {
          const cleanTitle = components.title
            .replace(/[^\w\s]/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
          
          searchAttempts.push({
            strategy: 'Title + mana cost search',
            query: `${cleanTitle} cmc:${components.cmc || components.mana_cost}`,
            url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(`${cleanTitle} cmc:${components.cmc || components.mana_cost}`)}`
          });
        }
        
        // Strategy 3: Use title + card type for type-specific search
        if (components.title && components.title.length >= 3 && cardType) {
          const cleanTitle = components.title
            .replace(/[^\w\s]/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
          
          searchAttempts.push({
            strategy: 'Title + type search',
            query: `${cleanTitle} t:${cardType}`,
            url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(`${cleanTitle} t:${cardType}`)}`
          });
        }
        
        // Strategy 4: Use type line + mana cost
        if (components.type_line && components.mana_cost) {
          const cleanTypeLine = components.type_line
            .replace(/[^\w\s\-]/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
          
          searchAttempts.push({
            strategy: 'Type line + mana cost search',
            query: `${cleanTypeLine} cmc:${components.cmc || components.mana_cost}`,
            url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(`${cleanTypeLine} cmc:${components.cmc || components.mana_cost}`)}`
          });
        }
        
        // Strategy 5: Use oracle text keywords for search
        if (components.oracle_text && components.oracle_text.length > 0) {
          // Extract key words from oracle text
          const keyWords = components.oracle_text
            .split(' ')
            .filter(word => word.length > 3)
            .slice(0, 3)
            .join(' ');
          
          if (keyWords.length > 0) {
            searchAttempts.push({
              strategy: 'Oracle text keywords search',
              query: keyWords,
              url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(keyWords)}`
            });
          }
        }
        
        // Strategy 6: Use power/toughness if available
        if (components.power_toughness && components.power_toughness.includes('/')) {
          const [power, toughness] = components.power_toughness.split('/');
          if (power && toughness) {
            searchAttempts.push({
              strategy: 'Power/toughness search',
              query: `pow:${power} tou:${toughness}`,
              url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(`pow:${power} tou:${toughness}`)}`
            });
          }
        }
        
        // Strategy 7: Use colors if available
        if (components.colors && components.colors.length > 0) {
          searchAttempts.push({
            strategy: 'Colors search',
            query: `c:${components.colors}`,
            url: `https://api.scryfall.com/cards/search?q=${encodeURIComponent(`c:${components.colors}`)}`
          });
        }
        
        console.log(`📊 Generated ${searchAttempts.length} search strategies from Claude AI components`);
        
        // Run search strategies with early termination for performance
        const allResults = [];
        const seenCardIds = new Set();
        const searchStartTime = Date.now();
        
        for (let i = 0; i < searchAttempts.length; i++) {
          const attempt = searchAttempts[i];
          const strategyStartTime = Date.now();
          console.log(`\n🎯 --- Strategy ${i + 1}: ${attempt.strategy} --- ${Date.now() - startTime}ms`);
          console.log('🔍 Query:', attempt.query);
          console.log('🌐 URL:', attempt.url);
          try {
            console.log('📡 Making Scryfall API request...');
            const response = await fetch(attempt.url);
            console.log(`📊 Response status: ${response.status} (${Date.now() - strategyStartTime}ms)`);
            if (response.ok) {
              const data = await response.json();
              let cards = [];
              if (attempt.url.includes('/cards/named')) {
                // Direct card found
                cards = [data];
              } else if (attempt.url.includes('/cards/search')) {
                if (data.data && data.data.length > 0) {
                  cards = data.data;
                  console.log(`📊 Search returned ${cards.length} results`);
                } else {
                  console.log('❌ No results in search API');
                }
              }
              // Add unique cards to allResults
              for (const card of cards) {
                if (!seenCardIds.has(card.id)) {
                  console.log(`📋 Adding card: ${card.name} (ID: ${card.id})`);
                  allResults.push(card);
                  seenCardIds.add(card.id);
                }
              }
              
              // Continue searching through all strategies for better accuracy
              // Removed early termination to ensure we find the best possible match
            } else {
              console.log(`❌ HTTP ${response.status}: ${response.statusText}`);
              if (response.status === 404) {
                console.log('🔍 Card not found with this strategy');
              }
            }
          } catch (error) {
            console.log(`❌ Network error: ${error.message}`);
          }
        }
        
        console.log(`\n📊 === SEARCH RESULTS SUMMARY ===`);
        console.log(`🔍 Total unique cards found: ${allResults.length}`);
        console.log(`📋 Cards: ${allResults.map(card => card.name).join(', ')}`);
        
        if (allResults.length === 0) {
          console.log('\n❌ === ALL SEARCH STRATEGIES FAILED ===');
          console.log(`🔍 Tried ${searchAttempts.length} different search approaches`);
          console.log(`📋 Claude AI extracted title: "${components.title}"`);
          console.log(`🎯 Card type: "${cardType}"`);
          throw new Error(`No cards found after trying ${searchAttempts.length} search strategies. AI Title: "${components.title}", Type: "${cardType}"`);
        }
        
        // Score each card by how well it matches the Claude-extracted fields
        function scoreCard(card) {
          if (!card || !card.name) {
            console.log(`⚠️ Invalid card object:`, card);
            return { score: 0, maxPossibleScore: 0, percentageScore: 0 };
          }
          
          let score = 0;
          let maxPossibleScore = 0;
          
          // Title (most important - weighted heavily)
          if (components.title && card.name) {
            maxPossibleScore += 8; // Increased weight for title
            const cleanTitle = components.title.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').trim();
            const cleanCardName = card.name.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').trim();
            
            if (cleanCardName === cleanTitle) {
              score += 8; // Exact match
            } else if (cleanCardName.includes(cleanTitle) || cleanTitle.includes(cleanCardName)) {
              score += 5; // Contains match
            } else {
              // Check word-by-word matching with more precision
              const titleWords = cleanTitle.split(' ').filter(word => word.length > 2);
              const cardWords = cleanCardName.split(' ').filter(word => word.length > 2);
              const matchingWords = titleWords.filter(word => 
                cardWords.some(cardWord => cardWord.includes(word) || word.includes(cardWord))
              );
              
              // More precise word matching
              if (matchingWords.length >= titleWords.length * 0.9) {
                score += 4; // 90% word match
              } else if (matchingWords.length >= titleWords.length * 0.7) {
                score += 3; // 70% word match
              } else if (matchingWords.length >= titleWords.length * 0.5) {
                score += 2; // 50% word match
              } else if (matchingWords.length >= 1) {
                score += 1; // At least one word matches
              }
            }
          }
          
          // Mana cost (exact match only)
          if (components.mana_cost && card.mana_cost) {
            maxPossibleScore += 4; // Increased weight for mana cost
            const cleanManaCost = components.mana_cost.replace(/[^A-Z0-9{}]/g, '');
            const cardManaCost = card.mana_cost.replace(/[^A-Z0-9{}]/g, '');
            if (cardManaCost === cleanManaCost) {
              score += 4;
            }
          }
          
          // Type line (partial match)
          if (components.type_line && card.type_line) {
            maxPossibleScore += 2;
            const cleanTypeLine = components.type_line.toLowerCase().split('—')[0].trim();
            const cardTypeLine = card.type_line.toLowerCase().split('—')[0].trim();
            if (cardTypeLine.includes(cleanTypeLine) || cleanTypeLine.includes(cardTypeLine)) {
              score += 2;
            }
          }
          
          // CMC (exact match)
          if (components.cmc && card.cmc) {
            maxPossibleScore += 1;
            if (Number(card.cmc) === Number(components.cmc)) {
              score += 1;
            }
          }
          
          // Colors (exact match)
          if (components.colors && card.colors) {
            maxPossibleScore += 1;
            if (card.colors.join('') === components.colors) {
              score += 1;
            }
          }
          
          // Power/toughness (exact match)
          if (components.power_toughness && card.power && card.toughness) {
            maxPossibleScore += 1;
            const pt = `${card.power}/${card.toughness}`;
            if (pt === components.power_toughness) {
              score += 1;
            }
          }
          
          // Calculate percentage score
          const percentageScore = maxPossibleScore > 0 ? (score / maxPossibleScore) * 100 : 0;
          return { score, maxPossibleScore, percentageScore };
        }
        
        // Rank all results
        console.log(`\n🔍 === SCORING ${allResults.length} CARDS ===`);
        allResults.forEach((card, index) => { 
          try {
            console.log(`📋 Scoring card ${index + 1}/${allResults.length}: ${card.name}`);
            const scoreResult = scoreCard(card);
            card._ai_score = scoreResult.score;
            card._ai_percentage = scoreResult.percentageScore;
            console.log(`✅ ${card.name}: ${card._ai_score}/${card._ai_percentage.toFixed(1)}%`);
          } catch (error) {
            console.log(`❌ Error scoring card ${card.name}: ${error.message}`);
            card._ai_score = 0;
            card._ai_percentage = 0;
          }
        });
        
        // Filter out any invalid results and sort
        const validResults = allResults.filter(card => card._ai_score !== undefined && card._ai_percentage !== undefined);
        
        if (validResults.length === 0) {
          console.log('\n❌ === NO VALID RESULTS AFTER SCORING ===');
          console.log(`🔍 Original results: ${allResults.length}`);
          console.log(`📋 Claude AI extracted title: "${components.title}"`);
          throw new Error('No valid cards found after scoring. This might indicate an issue with the AI extraction or scoring logic.');
        }
        
        validResults.sort((a, b) => b._ai_percentage - a._ai_percentage);
        bestCard = validResults[0];
        
        console.log(`\n🎉 === CARD MATCHING COMPLETE === ${Date.now() - startTime}ms`);
        console.log(`🏆 Best match: ${bestCard.name} (score: ${bestCard._ai_score}/${bestCard._ai_percentage.toFixed(1)}%)`);
        console.log(`📊 Top 3 matches:`);
        validResults.slice(0, 3).forEach((card, i) => {
          console.log(`  ${i + 1}. ${card.name} | ${card.type_line} | ${card.mana_cost || 'No mana cost'} | Score: ${card._ai_score}/${card._ai_percentage.toFixed(1)}%`);
        });
        
        // Check if the best match has sufficient confidence
        if (bestCard._ai_percentage < 40) {
          console.log(`⚠️ Best match has low confidence (${bestCard._ai_percentage.toFixed(1)}%), this might be incorrect`);
          console.log(`📋 AI extracted: "${components.title}" | Found: "${bestCard.name}"`);
        }
        
        // Get all printings of the best match to find the exact artwork
        console.log(`\n🖼️ === FINDING EXACT PRINTING === ${Date.now() - startTime}ms`);
        console.log(`🔍 Getting all printings of: ${bestCard.name}`);
        
        try {
          const printingsResponse = await fetch(`https://api.scryfall.com/cards/search?q=!"${bestCard.name}" unique:prints`);
          if (printingsResponse.ok) {
            const printingsData = await printingsResponse.json();
            const printings = printingsData.data || [];
            console.log(`📚 Found ${printings.length} printings of ${bestCard.name}`);
            
            // Debug: Log the first printing to see the structure
            if (printings.length > 0) {
              console.log('🔍 First printing structure:', JSON.stringify(printings[0], null, 2));
            }
            
            if (printings.length > 1) {
              console.log(`🖼️ Comparing scanned image with ${printings.length} different artworks...`);
              
              // Convert the scanned image to base64 for comparison (optimized for size)
              const imageConversionStart = Date.now();
              console.log(`🔄 Converting scanned image to base64... ${Date.now() - startTime}ms`);
              const scannedImageBase64 = await new Promise((resolve, reject) => {
                const xhr = new XMLHttpRequest();
                xhr.onload = function() {
                  const reader = new FileReader();
                  reader.onloadend = function() {
                    const base64data = reader.result.split(',')[1]; // Remove data:image/jpeg;base64, prefix
                    resolve(base64data);
                  };
                  reader.readAsDataURL(xhr.response);
                };
                xhr.onerror = reject;
                xhr.open('GET', img);
                xhr.responseType = 'blob';
                xhr.send();
              });
              
              console.log(`✅ Converted scanned image to base64, size: ${Math.round(scannedImageBase64.length / 1024)} KB (${Date.now() - imageConversionStart}ms)`);
              
              // Send the scanned image and all printing images to backend for comparison
              const mappedPrintings = printings.map(printing => ({
                id: printing.id,
                name: printing.name,
                set_name: printing.set_name,
                collector_number: printing.collector_number,
                image_url: printing.image_uris?.normal || printing.image_uris?.small || printing.image_uris?.png || '',
                set_code: printing.set,
                image_uris: printing.image_uris
              }));
              
              console.log('🔍 Mapped printings for comparison:', mappedPrintings.map(p => ({
                set_name: p.set_name,
                collector_number: p.collector_number,
                has_image_url: !!p.image_url,
                image_url: p.image_url
              })));
              
              const imageComparisonData = {
                scannedImageBase64: scannedImageBase64, // Send base64 data instead of URI
                printings: mappedPrintings
              };
              
              const comparisonStart = Date.now();
              console.log(`🖼️ Sending image comparison request... ${Date.now() - startTime}ms`);
              const comparisonResponse = await fetch('http://192.168.1.9:4000/compare-images', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(imageComparisonData)
              });
              
              if (comparisonResponse.ok) {
                const comparisonResult = await comparisonResponse.json();
                const bestPrinting = comparisonResult.best_match;
                console.log(`🎯 Best printing match: ${bestPrinting.set_name} #${bestPrinting.collector_number} (similarity: ${comparisonResult.similarity_score}) (${Date.now() - comparisonStart}ms)`);
                
                // Update the card with the specific printing details
                bestCard.set_name = bestPrinting.set_name;
                bestCard.collector_number = bestPrinting.collector_number;
                bestCard.set = bestPrinting.set_code;
                bestCard.image_uris = bestPrinting.image_uris;
                bestCard._exact_printing_found = true;
                bestCard._similarity_score = comparisonResult.similarity_score;
                bestCard._all_printings = mappedPrintings; // Store mapped printings for UI display
              } else {
                console.log(`⚠️ Image comparison failed, using first printing`);
                console.log(`❌ Comparison response status: ${comparisonResponse.status}`);
                try {
                  const errorText = await comparisonResponse.text();
                  console.log(`❌ Error response: ${errorText}`);
                } catch (e) {
                  console.log(`❌ Could not read error response: ${e.message}`);
                }
                bestCard._all_printings = mappedPrintings; // Still store mapped printings for UI
              }
            } else {
              console.log(`📚 Only one printing found, using that`);
              bestCard._all_printings = mappedPrintings;
            }
          } else {
            console.log(`⚠️ Failed to get printings, using original match`);
          }
        } catch (error) {
          console.log(`❌ Error getting printings: ${error.message}`);
        }
        
        console.log('🤖 === AI ANALYSIS PATH COMPLETED ===');
        console.log('bestCard at end of AI analysis:', bestCard?.name || 'null');
      } // End of AI analysis block
      
      // Debug: Check if we're in an unexpected state
      if (!bestCard && aiData.source !== 'database') {
        console.error('❌ === UNEXPECTED STATE ===');
        console.error('aiData.source:', aiData.source);
        console.error('aiData:', JSON.stringify(aiData, null, 2));
        throw new Error('Unexpected response from backend. Please try again.');
      }
      
      // Validate that we have a valid bestCard before proceeding
      if (!bestCard) {
        console.error('❌ === NO VALID CARD FOUND ===');
        console.error('bestCard is null or undefined');
        console.error('components:', components);
        console.error('searchAttempts:', searchAttempts);
        throw new Error('No valid card found after analysis. Please try again with a clearer image.');
      }
      
      console.log('✅ === VALIDATION PASSED ===');
      console.log('bestCard:', bestCard.name);
      console.log('components:', components?.title || 'N/A');
      console.log('searchAttempts:', searchAttempts?.length || 0);
      
      setJson({
        name: bestCard.name || 'Unknown Card',
        mana_cost: bestCard.mana_cost || '',
        type_line: bestCard.type_line || '',
        oracle_text: bestCard.oracle_text || '',
        colors: bestCard.colors || '',
        color_identity: bestCard.color_identity || '',
        set_name: bestCard.set_name || '',
        collector_number: bestCard.collector_number || '',
        rarity: bestCard.rarity || '',
        artist: bestCard.artist || '',
        image_uris: bestCard.image_uris || {},
        ai_title: components?.title || '',
        ai_mana_cost: components?.mana_cost || '',
        ai_type_line: components?.type_line || '',
        ai_oracle_text: components?.oracle_text || '',
        ai_power_toughness: components?.power_toughness || '',
        ai_colors: components?.colors || '',
        ai_cmc: components?.cmc || '',
        search_attempts: searchAttempts?.length || 0,
        exact_printing_found: bestCard._exact_printing_found || false,
        similarity_score: bestCard._similarity_score || null,
        all_printings: bestCard._all_printings || [],
        scanned_image: img,
        top_matches: validResults.slice(0, 3).map(card => ({
          name: card.name,
          score: card._ai_score,
          percentage: card._ai_percentage,
          mana_cost: card.mana_cost,
          type_line: card.type_line
        }))
      });
      
      console.log(`🎉 === SCAN COMPLETED === Total time: ${Date.now() - startTime}ms`);
    } catch (e) {
      console.error('Scan error:', e);
      Alert.alert('Error', `Could not identify card: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <ScrollView style={styles.container}>
      <View style={styles.header}>
        <Text style={styles.headerTitle}>MTG Card Scanner</Text>
      </View>

      {img && <Image source={{ uri: img }} style={styles.preview} />}
      <View style={styles.buttonContainer}>
        <Button title="Take Photo" onPress={takePhoto} />
        <Button title="Pick from Gallery" onPress={pickImage} />
      </View>
      <Button 
        title={loading ? "Scanning..." : "Scan Card"} 
        onPress={scanCard} 
        disabled={!img || loading} 
      />
      {json && (
        <View style={styles.result}>
          <Text style={styles.cardName}>{json.name}</Text>
          <Text style={styles.cardType}>{json.type_line}</Text>
          {json.oracle_text && (
            <Text style={styles.cardText}>{json.oracle_text}</Text>
          )}
          <Text style={styles.ocrText}>AI Title: {json.ai_title}</Text>
          <Text style={styles.ocrText}>AI Mana Cost: {json.ai_mana_cost}</Text>
          <Text style={styles.ocrText}>AI Type: {json.ai_type_line}</Text>
          <Text style={styles.ocrText}>AI Colors: {json.ai_colors}</Text>
          <Text style={styles.ocrText}>AI CMC: {json.ai_cmc}</Text>
          <Text style={styles.ocrText}>AI P/T: {json.ai_power_toughness}</Text>
          <Text style={styles.ocrText}>Search Attempts: {json.search_attempts}</Text>

          {json.top_matches && json.top_matches.length > 1 && (
            <View style={{ marginTop: 16 }}>
              <Text style={{ fontWeight: 'bold', fontSize: 15, marginBottom: 8 }}>Top Matches:</Text>
              {json.top_matches.map((match, idx) => (
                <View key={idx} style={[styles.matchContainer, idx === 0 && styles.bestMatch]}>
                  <Text style={[styles.matchName, idx === 0 && styles.bestMatchText]}>
                    {idx + 1}. {match.name} ({match.percentage.toFixed(1)}%)
                  </Text>
                  <Text style={styles.matchDetails}>
                    {match.mana_cost} • {match.type_line}
                  </Text>
                </View>
              ))}
            </View>
          )}

          {json.exact_printing_found && json.similarity_score !== null && (
            <View style={{ marginTop: 16 }}>
              <Text style={{ fontWeight: 'bold', fontSize: 15, marginBottom: 4 }}>Exact Printing Found:</Text>
              <Text style={{ fontSize: 14 }}>Set: {json.set_name}</Text>
              <Text style={{ fontSize: 14 }}>Collector Number: {json.collector_number}</Text>
              <Text style={{ fontSize: 14 }}>Similarity Score: {json.similarity_score.toFixed(2)}%</Text>
            </View>
          )}
          {json.all_printings && json.all_printings.length > 0 && (
            <View style={{ marginTop: 16 }}>
              <Text style={{ fontWeight: 'bold', fontSize: 15, marginBottom: 8 }}>All Printings Found ({json.all_printings.length}):</Text>
              <View style={styles.printingsGrid}>
                {json.all_printings.map((printing, idx) => (
                  <View key={idx} style={styles.printingContainer}>
                    {printing.image_url ? (
                      <Image source={{ uri: printing.image_url }} style={styles.printingImage} />
                    ) : (
                      <View style={[styles.printingImage, { backgroundColor: '#ddd', justifyContent: 'center', alignItems: 'center' }]}>
                        <Text style={{ color: '#666', fontSize: 12 }}>No Image</Text>
                      </View>
                    )}
                    <Text style={styles.printingLabel}>{printing.set_name} #{printing.collector_number}</Text>
                    <Text style={{ fontSize: 10, color: '#999', textAlign: 'center' }}>{printing.image_url ? 'Has Image' : 'No Image URL'}</Text>
                    {json.exact_printing_found && printing.set_name === json.set_name && printing.collector_number === json.collector_number && (
                      <View style={styles.similarityScore}>
                        <Text style={styles.similarityText}>{json.similarity_score.toFixed(1)}%</Text>
                      </View>
                    )}
                  </View>
                ))}
              </View>
            </View>
          )}
          {json.scanned_image && (
            <View style={{ marginTop: 16 }}>
              <Text style={{ fontWeight: 'bold', fontSize: 15, marginBottom: 4 }}>Scanned Image:</Text>
              <Image source={{ uri: json.scanned_image }} style={styles.preview} />
            </View>
          )}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { 
    flex: 1, 
    padding: 16, 
    backgroundColor: '#f5f5f5' 
  },
  header: {
    alignItems: 'center',
    marginBottom: 20,
    paddingHorizontal: 8,
  },
  headerTitle: {
    fontSize: 24,
    fontWeight: 'bold',
    color: '#2c3e50',
  },
  preview: { 
    width: '100%', 
    aspectRatio: 0.7, 
    marginVertical: 12, 
    borderRadius: 8, 
    backgroundColor: '#fff' 
  },
  buttonContainer: { 
    flexDirection: 'row', 
    justifyContent: 'space-around', 
    marginVertical: 10 
  },
  result: { 
    marginTop: 20, 
    backgroundColor: '#fff', 
    padding: 16, 
    borderRadius: 8, 
    shadowColor: '#000', 
    shadowOffset: { width: 0, height: 2 }, 
    shadowOpacity: 0.1, 
    shadowRadius: 4, 
    elevation: 3 
  },
  cardName: { 
    fontSize: 18, 
    fontWeight: 'bold', 
    marginBottom: 8, 
    color: '#333' 
  },
  cardType: { 
    fontSize: 14, 
    color: '#666', 
    marginBottom: 8 
  },
  cardText: { 
    fontSize: 14, 
    lineHeight: 20, 
    marginBottom: 12, 
    color: '#333' 
  },
  ocrText: { 
    fontSize: 12, 
    color: '#999', 
    fontStyle: 'italic' 
  },
  printingImage: {
    width: '100%',
    aspectRatio: 1.2,
    borderRadius: 8,
    backgroundColor: '#eee'
  },
  printingsGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    gap: 8
  },
  printingContainer: {
    width: '48%',
    position: 'relative',
    marginBottom: 12
  },
  printingLabel: {
    fontSize: 12,
    color: '#666',
    textAlign: 'center',
    marginTop: 4,
    fontWeight: '500'
  },
  similarityScore: {
    position: 'absolute',
    top: 8,
    right: 8,
    backgroundColor: 'rgba(0, 0, 0, 0.8)',
    borderRadius: 12,
    paddingHorizontal: 8,
    paddingVertical: 4
  },
  similarityText: {
    color: '#fff',
    fontSize: 12,
    fontWeight: 'bold'
  },
  matchContainer: {
    backgroundColor: '#f8f9fa',
    padding: 12,
    borderRadius: 8,
    marginBottom: 8,
    borderLeftWidth: 4,
    borderLeftColor: '#dee2e6'
  },
  bestMatch: {
    backgroundColor: '#e8f5e8',
    borderLeftColor: '#28a745'
  },
  matchName: {
    fontSize: 14,
    fontWeight: '600',
    color: '#495057',
    marginBottom: 4
  },
  bestMatchText: {
    color: '#155724',
    fontWeight: 'bold'
  },
  matchDetails: {
    fontSize: 12,
    color: '#6c757d',
    fontStyle: 'italic'
  }
}); 