import React, { useState, useEffect } from 'react';
import { 
  StyleSheet, 
  Text, 
  View, 
  TouchableOpacity, 
  Image, 
  ScrollView, 
  Alert,
  ActivityIndicator,
  Platform
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import * as ImagePicker from 'expo-image-picker';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

// Backend configuration
const getBackendUrl = () => {
  if (__DEV__) {
    // Development mode - check if running on device or simulator
    if (Platform.OS === 'android') {
      return 'http://10.0.2.2:3000'; // Android emulator
    } else {
      // For iOS: use localhost for simulator, WiFi IP for physical device
      return 'http://192.168.1.15:3000'; // Works for both simulator and device
    }
  }
  // Production mode - use your computer's IP address
  return 'http://192.168.1.15:3000'; // Update this with your computer's IP
};

export default function App() {
  const [selectedImage, setSelectedImage] = useState(null);
  const [scanResults, setScanResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [backendStatus, setBackendStatus] = useState('unknown');

  // Check backend health on app start
  useEffect(() => {
    checkBackendHealth();
  }, []);

  const checkBackendHealth = async () => {
    const backendUrl = getBackendUrl();
    console.log(`🔍 Checking backend health at: ${backendUrl}/health`);
    
    try {
      const response = await fetch(`${backendUrl}/health`, {
        method: 'GET',
        timeout: 10000, // 10 second timeout
      });
      
      if (response.ok) {
        const data = await response.json();
        setBackendStatus('online');
        console.log('✅ Backend is online:', data);
      } else {
        setBackendStatus('error');
        console.log('❌ Backend responded with error:', response.status, response.statusText);
      }
    } catch (error) {
      setBackendStatus('offline');
      console.log('❌ Backend connection failed:', error.message);
      console.log('🔧 Backend URL used:', backendUrl);
      console.log('📱 Platform:', Platform.OS);
      console.log('🔧 Dev mode:', __DEV__);
    }
  };

  const pickImageFromLibrary = async () => {
    try {
      // Request permission
      const permissionResult = await ImagePicker.requestMediaLibraryPermissionsAsync();
      
      if (permissionResult.granted === false) {
        Alert.alert('Permission Required', 'Permission to access photo library is required!');
        return;
      }

      // Pick image
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ImagePicker.MediaTypeOptions.Images,
        allowsEditing: true,
        aspect: [4, 3],
        quality: 0.8,
      });

      if (!result.canceled) {
        setSelectedImage(result.assets[0].uri);
        setScanResults(null); // Clear previous results
        console.log('📷 Image selected from library');
      }
    } catch (error) {
      console.error('Error picking image:', error);
      Alert.alert('Error', 'Failed to pick image from library');
    }
  };

  const takePhoto = async () => {
    try {
      // Request permission
      const permissionResult = await ImagePicker.requestCameraPermissionsAsync();
      
      if (permissionResult.granted === false) {
        Alert.alert('Permission Required', 'Permission to access camera is required!');
        return;
      }

      // Take photo
      const result = await ImagePicker.launchCameraAsync({
        allowsEditing: true,
        aspect: [4, 3],
        quality: 0.8,
      });

      if (!result.canceled) {
        setSelectedImage(result.assets[0].uri);
        setScanResults(null); // Clear previous results
        console.log('📷 Photo taken with camera');
      }
    } catch (error) {
      console.error('Error taking photo:', error);
      Alert.alert('Error', 'Failed to take photo');
    }
  };

  const scanCard = async () => {
    if (!selectedImage) {
      Alert.alert('No Image', 'Please select an image first');
      return;
    }

    if (backendStatus !== 'online') {
      Alert.alert('Backend Offline', 'Please make sure the backend server is running');
      return;
    }

    setLoading(true);
    setScanResults(null);

    try {
      console.log('🚀 Starting card scan...');
      
      // Prepare form data
      const formData = new FormData();
      formData.append('image', {
        uri: selectedImage,
        type: 'image/jpeg',
        name: 'card.jpg',
      });

      // Send request to backend
      const response = await fetch(`${getBackendUrl()}/scan`, {
        method: 'POST',
        body: formData,
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });

      if (!response.ok) {
        throw new Error(`Scan failed: ${response.status} ${response.statusText}`);
      }

      const results = await response.json();
      console.log('✅ Scan completed:', results);

      setScanResults(results);

      if (results.success && results.cards_identified > 0) {
        console.log(`🎉 Successfully identified ${results.cards_identified} cards`);
      } else {
        console.log('⚠️ No cards identified');
      }

    } catch (error) {
      console.error('❌ Scan error:', error);
      Alert.alert('Scan Failed', `Failed to scan card: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const renderBackendStatus = () => {
    const statusColors = {
      online: '#4CAF50',
      offline: '#F44336',
      error: '#FF9800',
      unknown: '#9E9E9E'
    };

    return (
      <View style={[styles.statusIndicator, { backgroundColor: statusColors[backendStatus] }]}>
        <Text style={styles.statusText}>
          Backend: {backendStatus.toUpperCase()}
        </Text>
      </View>
    );
  };

  const renderScanResults = () => {
    if (!scanResults) return null;

    return (
      <View style={styles.resultsContainer}>
        <Text style={styles.resultsTitle}>Scan Results</Text>
        
        <View style={styles.statsContainer}>
          <Text style={styles.statsText}>
            Cards Detected: {scanResults.cards_detected || 0}
          </Text>
          <Text style={styles.statsText}>
            Cards Identified: {scanResults.cards_identified || 0}
          </Text>
          <Text style={styles.statsText}>
            Processing Time: {scanResults.processing_time || 0}ms
          </Text>
        </View>

        {scanResults.cards && scanResults.cards.length > 0 ? (
          <ScrollView style={styles.cardsContainer}>
            {scanResults.cards.map((card, index) => (
              <View key={index} style={styles.cardResult}>
                <Text style={styles.cardIndex}>Card {index + 1}</Text>
                
                {card.success && card.best_match ? (
                  <View style={styles.cardDetails}>
                    <Text style={styles.cardName}>{card.best_match.name}</Text>
                    <Text style={styles.cardSet}>
                      {card.best_match.set_code} #{card.best_match.collector_number}
                    </Text>
                    <Text style={styles.cardType}>{card.best_match.type_line}</Text>
                    <Text style={styles.cardConfidence}>
                      Confidence: {(card.best_match.confidence * 100).toFixed(1)}%
                    </Text>
                    <Text style={styles.cardMethod}>
                      Method: {card.best_match.match_type}
                    </Text>
                    
                    {card.best_match.mana_cost && (
                      <Text style={styles.cardMana}>
                        Mana Cost: {card.best_match.mana_cost}
                      </Text>
                    )}
                  </View>
                ) : (
                  <View style={styles.cardNotFound}>
                    <Text style={styles.cardNotFoundText}>Card not identified</Text>
                    {card.error && (
                      <Text style={styles.cardError}>Error: {card.error}</Text>
                    )}
                  </View>
                )}
              </View>
            ))}
          </ScrollView>
        ) : (
          <View style={styles.noResults}>
            <Text style={styles.noResultsText}>No cards found in image</Text>
          </View>
        )}
      </View>
    );
  };

  return (
    <SafeAreaProvider>
      <SafeAreaView style={styles.container}>
        <StatusBar style="auto" />
        
        {/* Header */}
        <View style={styles.header}>
          <Text style={styles.title}>MTG Card Scanner</Text>
          {renderBackendStatus()}
        </View>

        <ScrollView style={styles.content}>
          {/* Image Display */}
          {selectedImage && (
            <View style={styles.imageContainer}>
              <Image source={{ uri: selectedImage }} style={styles.selectedImage} />
            </View>
          )}

          {/* Action Buttons */}
          <View style={styles.buttonContainer}>
            <TouchableOpacity style={styles.button} onPress={takePhoto}>
              <Text style={styles.buttonText}>📷 Take Photo</Text>
            </TouchableOpacity>
            
            <TouchableOpacity style={styles.button} onPress={pickImageFromLibrary}>
              <Text style={styles.buttonText}>🖼️ Pick from Gallery</Text>
            </TouchableOpacity>
            
            <TouchableOpacity 
              style={[styles.button, styles.scanButton, !selectedImage && styles.disabledButton]} 
              onPress={scanCard}
              disabled={!selectedImage || loading}
            >
              {loading ? (
                <ActivityIndicator color="#fff" />
              ) : (
                <Text style={styles.buttonText}>🔍 Scan Card</Text>
              )}
            </TouchableOpacity>
          </View>

          {/* Backend Status and Actions */}
          <View style={styles.systemContainer}>
            <TouchableOpacity style={styles.refreshButton} onPress={checkBackendHealth}>
              <Text style={styles.refreshButtonText}>🔄 Refresh Status</Text>
            </TouchableOpacity>
          </View>

          {/* Results */}
          {renderScanResults()}
        </ScrollView>
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  header: {
    backgroundColor: '#2c3e50',
    padding: 20,
    alignItems: 'center',
  },
  title: {
    fontSize: 24,
    fontWeight: 'bold',
    color: '#fff',
    marginBottom: 10,
  },
  statusIndicator: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 15,
  },
  statusText: {
    color: '#fff',
    fontSize: 12,
    fontWeight: 'bold',
  },
  content: {
    flex: 1,
    padding: 16,
  },
  imageContainer: {
    alignItems: 'center',
    marginBottom: 20,
  },
  selectedImage: {
    width: '100%',
    height: 300,
    borderRadius: 10,
    resizeMode: 'contain',
  },
  buttonContainer: {
    marginBottom: 20,
  },
  button: {
    backgroundColor: '#3498db',
    padding: 15,
    borderRadius: 10,
    alignItems: 'center',
    marginBottom: 10,
  },
  scanButton: {
    backgroundColor: '#27ae60',
  },
  disabledButton: {
    backgroundColor: '#bdc3c7',
  },
  buttonText: {
    color: '#fff',
    fontSize: 16,
    fontWeight: 'bold',
  },
  systemContainer: {
    marginBottom: 20,
    alignItems: 'center',
  },
  refreshButton: {
    backgroundColor: '#95a5a6',
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 20,
  },
  refreshButtonText: {
    color: '#fff',
    fontSize: 14,
  },
  resultsContainer: {
    backgroundColor: '#fff',
    borderRadius: 10,
    padding: 16,
    marginBottom: 20,
  },
  resultsTitle: {
    fontSize: 20,
    fontWeight: 'bold',
    marginBottom: 15,
    color: '#2c3e50',
  },
  statsContainer: {
    marginBottom: 15,
    padding: 10,
    backgroundColor: '#ecf0f1',
    borderRadius: 8,
  },
  statsText: {
    fontSize: 14,
    color: '#7f8c8d',
    marginBottom: 2,
  },
  cardsContainer: {
    maxHeight: 400,
  },
  cardResult: {
    backgroundColor: '#f8f9fa',
    padding: 12,
    marginBottom: 10,
    borderRadius: 8,
    borderLeftWidth: 4,
    borderLeftColor: '#3498db',
  },
  cardIndex: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#2c3e50',
    marginBottom: 8,
  },
  cardDetails: {
    paddingLeft: 10,
  },
  cardName: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#27ae60',
    marginBottom: 4,
  },
  cardSet: {
    fontSize: 14,
    color: '#7f8c8d',
    marginBottom: 2,
  },
  cardType: {
    fontSize: 14,
    color: '#34495e',
    marginBottom: 2,
  },
  cardConfidence: {
    fontSize: 12,
    color: '#e67e22',
    marginBottom: 2,
  },
  cardMethod: {
    fontSize: 12,
    color: '#9b59b6',
    marginBottom: 2,
  },
  cardMana: {
    fontSize: 12,
    color: '#3498db',
  },
  cardNotFound: {
    paddingLeft: 10,
  },
  cardNotFoundText: {
    fontSize: 16,
    color: '#e74c3c',
    fontStyle: 'italic',
  },
  cardError: {
    fontSize: 12,
    color: '#c0392b',
    marginTop: 4,
  },
  noResults: {
    alignItems: 'center',
    padding: 20,
  },
  noResultsText: {
    fontSize: 16,
    color: '#7f8c8d',
    fontStyle: 'italic',
  },
});