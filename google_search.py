import os
import json
import uuid
import requests
from datetime import datetime
from dotenv import load_dotenv
from azure.ai.textanalytics import TextAnalyticsClient
from azure.core.credentials import AzureKeyCredential
from azure.cosmos import CosmosClient, exceptions

# Load environment variables
load_dotenv()

# Google Custom Search API Configuration
GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY')
GOOGLE_CSE_ID = os.getenv('GOOGLE_CSE_ID')

# Azure Configuration
AZURE_LANGUAGE_KEY = os.getenv('AZURE_LANGUAGE_KEY')
AZURE_LANGUAGE_ENDPOINT = os.getenv('AZURE_LANGUAGE_ENDPOINT')
AZURE_COSMOS_ENDPOINT = os.getenv('AZURE_COSMOS_ENDPOINT')
AZURE_COSMOS_KEY = os.getenv('AZURE_COSMOS_KEY')
DATABASE_NAME = "ReputationDB"
CONTAINER_NAME = "SearchResults"

def google_search(query, num_results=10):
    """Search Google using Custom Search API"""
    results = []
    start = 1
    
    while len(results) < num_results:
        url = f"https://www.googleapis.com/customsearch/v1"
        params = {
            'q': query,
            'key': GOOGLE_API_KEY,
            'cx': GOOGLE_CSE_ID,
            'start': start,
            'num': min(10, num_results - len(results))
        }
        
        response = requests.get(url, params=params)
        data = response.json()
        
        if 'items' not in data:
            break
            
        results.extend(data['items'])
        start += 10
        
        # If we've got all results or there are no more pages
        if len(results) >= num_results or 'nextPage' not in data.get('queries', {}):
            break
            
    return results[:num_results]

def analyze_sentiment(text):
    """Analyze sentiment using Azure Text Analytics"""
    if not AZURE_LANGUAGE_KEY or not AZURE_LANGUAGE_ENDPOINT:
        return {"sentiment": "neutral", "confidence_scores": {"positive": 0, "neutral": 1, "negative": 0}}
    
    endpoint = AZURE_LANGUAGE_ENDPOINT
    credential = AzureKeyCredential(AZURE_LANGUAGE_KEY)
    text_analytics_client = TextAnalyticsClient(endpoint=endpoint, credential=credential)
    
    try:
        response = text_analytics_client.analyze_sentiment(documents=[text])[0]
        return {
            "sentiment": response.sentiment,
            "confidence_scores": {
                "positive": response.confidence_scores.positive,
                "neutral": response.confidence_scores.neutral,
                "negative": response.confidence_scores.negative
            }
        }
    except Exception as e:
        print(f"Error in sentiment analysis: {e}")
        return {"sentiment": "neutral", "confidence_scores": {"positive": 0, "neutral": 1, "negative": 0}}

def get_cosmos_container():
    """Get or create Cosmos DB container"""
    if not all([AZURE_COSMOS_ENDPOINT, AZURE_COSMOS_KEY]):
        print("Warning: Azure Cosmos DB credentials not fully configured.")
        return None
        
    try:
        # Add padding to the key if needed
        key = AZURE_COSMOS_KEY.rstrip('=')
        key = key + '=' * (4 - len(key) % 4) if len(key) % 4 else key
            
        client = CosmosClient(AZURE_COSMOS_ENDPOINT, key)
        database = client.create_database_if_not_exists(id=DATABASE_NAME)
        container = database.create_container_if_not_exists(
            id=CONTAINER_NAME,
            partition_key="/id",
            offer_throughput=400
        )
        print("Successfully connected to Cosmos DB")
        return container
    except Exception as e:
        print(f"Warning: Could not connect to Cosmos DB: {str(e)}")
        print("Continuing without database functionality...")
        return None

def save_to_cosmos(container, result, analysis):
    """Save search result and analysis to Cosmos DB"""
    if not container:
        return
        
    try:
        # Generate a unique ID if link is not available
        doc_id = result.get('link')
        if not doc_id:
            doc_id = str(uuid.uuid4())
            
        document = {
            'id': doc_id,
            'title': result.get('title', 'Untitled Result'),
            'link': result.get('link', ''),
            'snippet': result.get('snippet', ''),
            'sentiment': analysis.get('sentiment', 'neutral'),
            'confidence_scores': analysis.get('confidence_scores', {"positive": 0, "neutral": 1, "negative": 0}),
            'risk_score': calculate_risk_score(analysis),
            'pii_detected': False,
            'timestamp': result.get('cacheId', str(datetime.utcnow()))
        }
        
        container.upsert_item(body=document)
        print(f"Saved to Cosmos DB: {document['title']}")
        
    except Exception as e:
        error_msg = str(e).lower()
        print(f"Error saving to Cosmos DB: {error_msg}")
        
        if 'resource with specified id' in error_msg and 'conflicts' in error_msg:
            print("  Note: This usually means the document already exists in the database.")
        elif 'unauthorized' in error_msg:
            print("  Authentication failed. Please check your Cosmos DB credentials.")
        elif 'forbidden' in error_msg:
            print("  Permission denied. Check if your Cosmos DB key has write permissions.")
        elif 'not found' in error_msg:
            print("  The specified database or container was not found.")
        else:
            print("  An unexpected error occurred while saving to the database.")

def calculate_risk_score(analysis):
    """Calculate risk score based on sentiment analysis"""
    if analysis['sentiment'] == 'negative':
        return int(analysis['confidence_scores']['negative'] * 100)
    elif analysis['sentiment'] == 'positive':
        return int(100 - (analysis['confidence_scores']['positive'] * 100))
    return 50  # Neutral

def main():
    # Get brand from environment variables
    load_dotenv()
    brand = os.getenv("BRAND", "Wipro")  # Default to Wipro if not set
    
    print(f"Searching for: {brand}")
    results = google_search(brand, num_results=5)
    
    if not results:
        print("No results found.")
        return
    
    # Initialize Cosmos DB container
    container = None
    if AZURE_COSMOS_ENDPOINT and AZURE_COSMOS_KEY:
        container = get_cosmos_container()
    
    # Process each result
    for i, result in enumerate(results, 1):
        print(f"\n--- Result {i} ---")
        print(f"Title: {result.get('title')}")
        print(f"Link: {result.get('link')}")
        print(f"Snippet: {result.get('snippet', '')[:200]}...")
        
        # Analyze sentiment
        text_to_analyze = f"{result.get('title', '')} {result.get('snippet', '')}"
        analysis = analyze_sentiment(text_to_analyze)
        
        print(f"\nSentiment: {analysis['sentiment'].upper()}")
        print(f"Confidence: {analysis['confidence_scores']}")
        
        # Save to Cosmos DB if configured
        if container:
            save_to_cosmos(container, result, analysis)

if __name__ == "__main__":
    main()
