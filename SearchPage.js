import React, { useState, useEffect } from 'react';
import { 
  View, 
  Text, 
  TextInput, 
  TouchableOpacity, 
  ScrollView, 
  StyleSheet, 
  Alert, 
  ActivityIndicator,
  Image,
  FlatList
} from 'react-native';

export default function SearchPage() {
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [searchHistory, setSearchHistory] = useState([]);
  
  // Filter states
  const [selectedColors, setSelectedColors] = useState([]);
  const [selectedManaCost, setSelectedManaCost] = useState(null);
  const [selectedSet, setSelectedSet] = useState(null);
  const [selectedType, setSelectedType] = useState(null);

  // Filter options
  const colorFilters = [
    { label: 'White', value: 'W', color: '#f8f9fa' },
    { label: 'Blue', value: 'U', color: '#007bff' },
    { label: 'Black', value: 'B', color: '#343a40' },
    { label: 'Red', value: 'R', color: '#dc3545' },
    { label: 'Green', value: 'G', color: '#28a745' },
    { label: 'Colorless', value: 'C', color: '#6c757d' }
  ];

  const manaCostFilters = [
    { label: '0', value: '0' },
    { label: '1', value: '1' },
    { label: '2', value: '2' },
    { label: '3', value: '3' },
    { label: '4', value: '4' },
    { label: '5+', value: '5+' }
  ];

  const setFilters = [
    { label: 'Core Set', value: 'core' },
    { label: 'Commander', value: 'cmd' },
    { label: 'Modern', value: 'modern' },
    { label: 'Pioneer', value: 'pioneer' },
    { label: 'Standard', value: 'standard' },
    { label: 'Legacy', value: 'legacy' }
  ];

  const typeFilters = [
    { label: 'Creature', value: 'creature' },
    { label: 'Instant', value: 'instant' },
    { label: 'Sorcery', value: 'sorcery' },
    { label: 'Enchantment', value: 'enchantment' },
    { label: 'Artifact', value: 'artifact' },
    { label: 'Land', value: 'land' }
  ];

  const performSearch = async (query) => {
    if (!query.trim() && selectedColors.length === 0 && !selectedManaCost && !selectedSet && !selectedType) {
      Alert.alert('Search Error', 'Please enter a search term or select filters');
      return;
    }

    setLoading(true);
    const startTime = Date.now();

    try {
      console.log(`🔍 === SEARCH STARTED === ${new Date().toISOString()}`);
      console.log(`📋 Searching for: "${query}"`);
      console.log(`🎨 Colors: ${selectedColors.join(', ')}`);
      console.log(`💎 Mana Cost: ${selectedManaCost}`);
      console.log(`📦 Set: ${selectedSet}`);
      console.log(`📝 Type: ${selectedType}`);

      // Build search query with filters
      let searchQuery = query;
      if (selectedColors.length > 0) {
        searchQuery += ` c:${selectedColors.join('')}`;
      }
      if (selectedManaCost) {
        if (selectedManaCost === '5+') {
          searchQuery += ' cmc>=5';
        } else {
          searchQuery += ` cmc:${selectedManaCost}`;
        }
      }
      if (selectedSet) {
        searchQuery += ` set:${selectedSet}`;
      }
      if (selectedType) {
        searchQuery += ` t:${selectedType}`;
      }

      // For now, we'll use the simple search endpoint and filter client-side
      // In the future, we can implement advanced search with filters
      const response = await fetch('http://192.168.1.9:4000/search', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          cardName: query || 'a', // Use 'a' to get all cards if no query
          maxResults: 200
        }),
      });

      if (!response.ok) {
        throw new Error('Search request failed');
      }

      const data = await response.json();
      console.log(`✅ Search completed: ${Date.now() - startTime}ms`);
      console.log(`📊 Found ${data.total_matches} initial matches`);

      if (data.success && data.matches) {
        // Apply filters client-side
        let filteredResults = data.matches;
        
        // Filter by colors
        if (selectedColors.length > 0) {
          filteredResults = filteredResults.filter(card => {
            const cardColors = card.colors || '';
            return selectedColors.some(color => cardColors.includes(color));
          });
        }
        
        // Filter by mana cost
        if (selectedManaCost) {
          filteredResults = filteredResults.filter(card => {
            const cmc = card.cmc || 0;
            if (selectedManaCost === '5+') {
              return cmc >= 5;
            } else {
              return cmc === parseInt(selectedManaCost);
            }
          });
        }
        
        // Filter by set (simplified - just check if set name contains the filter)
        if (selectedSet) {
          filteredResults = filteredResults.filter(card => {
            const setCode = card.set_code || '';
            return setCode.toLowerCase().includes(selectedSet.toLowerCase());
          });
        }
        
        // Filter by type
        if (selectedType) {
          filteredResults = filteredResults.filter(card => {
            const typeLine = card.type_line || '';
            return typeLine.toLowerCase().includes(selectedType.toLowerCase());
          });
        }
        
        console.log(`📊 After filtering: ${filteredResults.length} matches`);
        setSearchResults(filteredResults);
        
        // Add to search history
        const historyQuery = query || `Filters: ${selectedColors.join(',')} ${selectedManaCost} ${selectedSet} ${selectedType}`;
        if (!searchHistory.includes(historyQuery)) {
          setSearchHistory(prev => [historyQuery, ...prev.slice(0, 9)]); // Keep last 10 searches
        }
      } else {
        setSearchResults([]);
        Alert.alert('No Results', 'No cards found matching your search criteria');
      }

    } catch (error) {
      console.error('❌ Search error:', error);
      Alert.alert('Search Error', 'Failed to search database. Please try again.');
      setSearchResults([]);
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = () => {
    performSearch(searchQuery);
  };

  // Auto-search when filters change
  useEffect(() => {
    if (selectedColors.length > 0 || selectedManaCost || selectedSet || selectedType) {
      performSearch(searchQuery);
    }
  }, [selectedColors, selectedManaCost, selectedSet, selectedType]);

  const handleHistorySearch = (historyItem) => {
    setSearchQuery(historyItem);
    performSearch(historyItem);
  };

  const toggleColorFilter = (color) => {
    setSelectedColors(prev => 
      prev.includes(color) 
        ? prev.filter(c => c !== color)
        : [...prev, color]
    );
  };

  const toggleManaCostFilter = (cost) => {
    setSelectedManaCost(prev => prev === cost ? null : cost);
  };

  const toggleSetFilter = (set) => {
    setSelectedSet(prev => prev === set ? null : set);
  };

  const toggleTypeFilter = (type) => {
    setSelectedType(prev => prev === type ? null : type);
  };

  const clearAllFilters = () => {
    setSelectedColors([]);
    setSelectedManaCost(null);
    setSelectedSet(null);
    setSelectedType(null);
  };

  const renderCard = ({ item }) => (
    <View style={styles.cardContainer}>
      <View style={styles.cardHeader}>
        <Text style={styles.cardName}>{item.name}</Text>
        <Text style={styles.manaCost}>{item.mana_cost || ''}</Text>
      </View>
      
      <View style={styles.cardImageContainer}>
        {item.image_url ? (
          <Image 
            source={{ uri: item.image_url }} 
            style={styles.cardImage}
            resizeMode="contain"
          />
        ) : (
          <View style={styles.noImageContainer}>
            <Text style={styles.noImageText}>No Image</Text>
          </View>
        )}
      </View>
      
      <View style={styles.cardDetails}>
        <Text style={styles.typeLine}>{item.type_line || ''}</Text>
        <Text style={styles.oracleText} numberOfLines={3}>
          {item.oracle_text || ''}
        </Text>
        
        <View style={styles.cardFooter}>
          <Text style={styles.setInfo}>
            {item.set_name} #{item.collector_number}
          </Text>
          <Text style={styles.cmc}>CMC: {item.cmc || 'N/A'}</Text>
        </View>
        
        {item.colors && (
          <View style={styles.colorIndicator}>
            <Text style={styles.colorText}>
              Colors: {item.colors}
            </Text>
          </View>
        )}
      </View>
    </View>
  );

  return (
    <View style={styles.container}>
      {/* Header */}
      <View style={styles.header}>
        <Text style={styles.headerTitle}>MTG Card Search</Text>
      </View>

      {/* Search Input */}
      <View style={styles.searchContainer}>
        <TextInput
          style={styles.searchInput}
          placeholder="Search cards by name..."
          value={searchQuery}
          onChangeText={setSearchQuery}
          onSubmitEditing={handleSearch}
          returnKeyType="search"
        />
        <TouchableOpacity 
          style={styles.searchButton} 
          onPress={handleSearch}
          disabled={loading}
        >
          {loading ? (
            <ActivityIndicator size="small" color="#fff" />
          ) : (
            <Text style={styles.searchButtonText}>Search</Text>
          )}
        </TouchableOpacity>
      </View>

      {/* Filters */}
      <ScrollView style={styles.filtersContainer} showsVerticalScrollIndicator={false}>
        {/* Color Filters */}
        <View style={styles.filterSection}>
          <Text style={styles.filterTitle}>Colors:</Text>
          <View style={styles.filterRow}>
            {colorFilters.map((filter) => (
              <TouchableOpacity
                key={filter.value}
                style={[
                  styles.filterButton,
                  { backgroundColor: filter.color },
                  selectedColors.includes(filter.value) && styles.selectedFilter
                ]}
                onPress={() => toggleColorFilter(filter.value)}
              >
                <Text style={[
                  styles.filterText,
                  selectedColors.includes(filter.value) && styles.selectedFilterText
                ]}>
                  {filter.label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        {/* Mana Cost Filters */}
        <View style={styles.filterSection}>
          <Text style={styles.filterTitle}>Mana Cost:</Text>
          <View style={styles.filterRow}>
            {manaCostFilters.map((filter) => (
              <TouchableOpacity
                key={filter.value}
                style={[
                  styles.filterButton,
                  selectedManaCost === filter.value && styles.selectedFilter
                ]}
                onPress={() => toggleManaCostFilter(filter.value)}
              >
                <Text style={[
                  styles.filterText,
                  selectedManaCost === filter.value && styles.selectedFilterText
                ]}>
                  {filter.label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        {/* Type Filters */}
        <View style={styles.filterSection}>
          <Text style={styles.filterTitle}>Card Type:</Text>
          <View style={styles.filterRow}>
            {typeFilters.map((filter) => (
              <TouchableOpacity
                key={filter.value}
                style={[
                  styles.filterButton,
                  selectedType === filter.value && styles.selectedFilter
                ]}
                onPress={() => toggleTypeFilter(filter.value)}
              >
                <Text style={[
                  styles.filterText,
                  selectedType === filter.value && styles.selectedFilterText
                ]}>
                  {filter.label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        {/* Set Filters */}
        <View style={styles.filterSection}>
          <Text style={styles.filterTitle}>Set/Format:</Text>
          <View style={styles.filterRow}>
            {setFilters.map((filter) => (
              <TouchableOpacity
                key={filter.value}
                style={[
                  styles.filterButton,
                  selectedSet === filter.value && styles.selectedFilter
                ]}
                onPress={() => toggleSetFilter(filter.value)}
              >
                <Text style={[
                  styles.filterText,
                  selectedSet === filter.value && styles.selectedFilterText
                ]}>
                  {filter.label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        {/* Clear Filters Button */}
        {(selectedColors.length > 0 || selectedManaCost || selectedSet || selectedType) && (
          <View style={styles.clearFiltersContainer}>
            <TouchableOpacity
              style={styles.clearFiltersButton}
              onPress={clearAllFilters}
            >
              <Text style={styles.clearFiltersText}>Clear All Filters</Text>
            </TouchableOpacity>
          </View>
        )}
      </ScrollView>

      {/* Search History */}
      {searchHistory.length > 0 && (
        <View style={styles.historyContainer}>
          <Text style={styles.historyTitle}>Recent Searches:</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false}>
            {searchHistory.map((item, index) => (
              <TouchableOpacity
                key={index}
                style={styles.historyButton}
                onPress={() => handleHistorySearch(item)}
              >
                <Text style={styles.historyText}>{item}</Text>
              </TouchableOpacity>
            ))}
          </ScrollView>
        </View>
      )}

      {/* Results */}
      <View style={styles.resultsContainer}>
        {searchResults.length > 0 ? (
          <>
            <Text style={styles.resultsTitle}>
              Found {searchResults.length} cards:
            </Text>
            <FlatList
              data={searchResults}
              renderItem={renderCard}
              keyExtractor={(item) => item.card_id || item.name}
              showsVerticalScrollIndicator={false}
              contentContainerStyle={styles.resultsList}
            />
          </>
        ) : !loading && searchQuery ? (
          <View style={styles.noResultsContainer}>
            <Text style={styles.noResultsText}>No cards found</Text>
            <Text style={styles.noResultsSubtext}>
              Try a different search term or check your spelling
            </Text>
          </View>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  header: {
    alignItems: 'center',
    padding: 16,
    backgroundColor: '#2c3e50',
  },
  headerTitle: {
    color: '#fff',
    fontSize: 20,
    fontWeight: 'bold',
  },
  searchContainer: {
    flexDirection: 'row',
    padding: 16,
    backgroundColor: '#fff',
    borderBottomWidth: 1,
    borderBottomColor: '#e0e0e0',
  },
  searchInput: {
    flex: 1,
    borderWidth: 1,
    borderColor: '#ddd',
    borderRadius: 8,
    padding: 12,
    fontSize: 16,
    marginRight: 8,
  },
  searchButton: {
    backgroundColor: '#3498db',
    paddingHorizontal: 20,
    paddingVertical: 12,
    borderRadius: 8,
    justifyContent: 'center',
    alignItems: 'center',
    minWidth: 80,
  },
  searchButtonText: {
    color: '#fff',
    fontSize: 16,
    fontWeight: '600',
  },
  filtersContainer: {
    backgroundColor: '#fff',
    borderBottomWidth: 1,
    borderBottomColor: '#e0e0e0',
    maxHeight: 300,
  },
  filterSection: {
    padding: 16,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
  },
  filterTitle: {
    fontSize: 16,
    fontWeight: '600',
    marginBottom: 8,
    color: '#2c3e50',
  },
  filterRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  filterButton: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: '#ddd',
    backgroundColor: '#f8f9fa',
    minWidth: 60,
    alignItems: 'center',
  },
  filterText: {
    fontSize: 14,
    color: '#2c3e50',
    fontWeight: '500',
  },
  selectedFilter: {
    backgroundColor: '#3498db',
    borderColor: '#3498db',
  },
  selectedFilterText: {
    color: '#fff',
    fontWeight: '600',
  },
  clearFiltersContainer: {
    padding: 16,
    alignItems: 'center',
  },
  clearFiltersButton: {
    backgroundColor: '#e74c3c',
    paddingHorizontal: 20,
    paddingVertical: 8,
    borderRadius: 20,
  },
  clearFiltersText: {
    color: '#fff',
    fontSize: 14,
    fontWeight: '600',
  },
  historyContainer: {
    padding: 16,
    backgroundColor: '#fff',
    borderBottomWidth: 1,
    borderBottomColor: '#e0e0e0',
  },
  historyTitle: {
    fontSize: 16,
    fontWeight: '600',
    marginBottom: 8,
    color: '#2c3e50',
  },
  historyButton: {
    backgroundColor: '#e8f4fd',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    marginRight: 8,
    borderWidth: 1,
    borderColor: '#3498db',
  },
  historyText: {
    fontSize: 14,
    color: '#2980b9',
  },
  resultsContainer: {
    flex: 1,
    padding: 16,
  },
  resultsTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 16,
    color: '#2c3e50',
  },
  resultsList: {
    paddingBottom: 20,
  },
  cardContainer: {
    backgroundColor: '#fff',
    borderRadius: 12,
    marginBottom: 16,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.1,
    shadowRadius: 4,
    elevation: 3,
    overflow: 'hidden',
  },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 16,
    backgroundColor: '#34495e',
  },
  cardName: {
    flex: 1,
    fontSize: 18,
    fontWeight: 'bold',
    color: '#fff',
  },
  manaCost: {
    fontSize: 16,
    color: '#f39c12',
    fontWeight: '600',
  },
  cardImageContainer: {
    height: 200,
    backgroundColor: '#f8f9fa',
  },
  cardImage: {
    width: '100%',
    height: '100%',
  },
  noImageContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: '#ecf0f1',
  },
  noImageText: {
    color: '#7f8c8d',
    fontSize: 16,
  },
  cardDetails: {
    padding: 16,
  },
  typeLine: {
    fontSize: 16,
    fontWeight: '600',
    color: '#2c3e50',
    marginBottom: 8,
  },
  oracleText: {
    fontSize: 14,
    color: '#34495e',
    lineHeight: 20,
    marginBottom: 12,
  },
  cardFooter: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  setInfo: {
    fontSize: 14,
    color: '#7f8c8d',
  },
  cmc: {
    fontSize: 14,
    color: '#e74c3c',
    fontWeight: '600',
  },
  colorIndicator: {
    backgroundColor: '#e8f4fd',
    padding: 8,
    borderRadius: 6,
  },
  colorText: {
    fontSize: 12,
    color: '#2980b9',
    fontWeight: '500',
  },
  noResultsContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
  noResultsText: {
    fontSize: 20,
    fontWeight: 'bold',
    color: '#7f8c8d',
    marginBottom: 8,
  },
  noResultsSubtext: {
    fontSize: 16,
    color: '#95a5a6',
    textAlign: 'center',
  },
}); 