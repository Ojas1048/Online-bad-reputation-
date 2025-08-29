import os
import uuid
import requests
import datetime as dt
from typing import List, Dict, Tuple
from dotenv import load_dotenv
from azure.ai.textanalytics import TextAnalyticsClient, RecognizePiiEntitiesResult, AnalyzeSentimentResult
from azure.core.credentials import AzureKeyCredential
from azure.cosmos import CosmosClient, ContainerProxy, PartitionKey

# Load environment variables
load_dotenv()

# Configuration
class Config:
    # Google Custom Search
    GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
    GOOGLE_CSE_CX = os.getenv("GOOGLE_CSE_ID")  # Using CSE_ID from .env
    
    # Azure AI Language
    LANG_ENDPOINT = os.getenv("AZURE_LANGUAGE_ENDPOINT")
    LANG_KEY = os.getenv("AZURE_LANGUAGE_KEY")
    
    # Azure Cosmos DB
    COSMOS_ENDPOINT = os.getenv("AZURE_COSMOS_ENDPOINT")
    COSMOS_KEY = os.getenv("AZURE_COSMOS_KEY")
    COSMOS_DB = "mentions"
    COSMOS_CONTAINER = "posts"
    
    # Brand to monitor (can be overridden)
    BRAND = os.getenv("BRAND", "GOOGLE")
    
    # Search settings
    SEARCH_RESULTS_PER_QUERY = 10

# Initialize Azure clients
try:
    language_client = TextAnalyticsClient(
        endpoint=Config.LANG_ENDPOINT, 
        credential=AzureKeyCredential(Config.LANG_KEY)
    )
    
    cosmos_client = CosmosClient(Config.COSMOS_ENDPOINT, credential=Config.COSMOS_KEY)
    database = cosmos_client.create_database_if_not_exists(id=Config.COSMOS_DB)
    container = database.create_container_if_not_exists(
        id=Config.COSMOS_CONTAINER,
        partition_key=PartitionKey(path="/brand")
    )
except Exception as e:
    print(f"Error initializing Azure clients: {str(e)}")
    raise

def google_search(query: str, num: int = Config.SEARCH_RESULTS_PER_QUERY) -> List[Dict]:
    """Search Google Custom Search API for mentions of the query."""
    url = "https://www.googleapis.com/customsearch/v1"
    params = {
        "q": query,
        "key": Config.GOOGLE_API_KEY,
        "cx": Config.GOOGLE_CSE_CX,
        "num": min(num, 10)  # Google CSE max is 10 results per request
    }
    
    try:
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        data = response.json()
        
        results = []
        for item in data.get("items", []):
            results.append({
                "title": item.get("title", ""),
                "link": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "publishedAt": item.get("pagemap", {}).get("metatags", [{}])[0].get("article:published_time", 
                                     dt.datetime.utcnow().isoformat() + "Z")
            })
        return results
        
    except requests.exceptions.RequestException as e:
        print(f"Error searching Google: {str(e)}")
        return []

def analyze_mentions(texts: List[str]) -> Tuple[List[AnalyzeSentimentResult], List[RecognizePiiEntitiesResult]]:
    """Analyze text for sentiment and PII using Azure AI Language service."""
    if not texts:
        return [], []
    
    # Process in batches of 5 (Azure Text Analytics limit)
    batch_size = 5
    all_sentiment_results = []
    all_pii_results = []
    
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        
        # Analyze sentiment for batch
        sentiment_batch = language_client.analyze_sentiment(
            documents=batch,
            show_opinion_mining=True
        )
        
        # Detect PII for batch
        pii_batch = language_client.recognize_pii_entities(
            documents=batch,
            language="en"
        )
        
        all_sentiment_results.extend(sentiment_batch)
        all_pii_results.extend(pii_batch)
    
    return all_sentiment_results, all_pii_results

def compute_risk(negative_score: float, pii_detected: bool) -> int:
    """Calculate risk score based on sentiment and PII detection."""
    return min(100, round((negative_score * 70.0) + (30.0 if pii_detected else 0.0)))

def process_and_store_mentions(brand: str, mentions: List[Dict], container: ContainerProxy, batch_size: int = 5) -> int:
    """Process mentions through Azure AI and store in Cosmos DB.
    
    Args:
        brand: The brand name being monitored
        mentions: List of mention dictionaries with title, link, and snippet
        container: Cosmos DB container client
        batch_size: Number of documents to process in each batch (default: 5)
    """
    if not mentions:
        return 0
    
    processed_count = 0
    
    # Process in batches to respect API limits
    for i in range(0, len(mentions), batch_size):
        batch = mentions[i:i + batch_size]
        
        # Prepare text for analysis
        texts = [f"{m.get('title', '')}. {m.get('snippet', '')}" for m in batch]
        
        try:
            # Analyze sentiment and PII for this batch
            sentiment_results, pii_results = analyze_mentions(texts)
            
            # Process each item in the batch
            for j, mention in enumerate(batch):
                try:
                    sentiment = sentiment_results[j]
                    pii = pii_results[j]
                    
                    # Calculate risk score
                    negative_score = sentiment.confidence_scores.negative
                    pii_detected = len(pii.entities) > 0
                    risk_score = compute_risk(negative_score, pii_detected)
                    
                    # Prepare document for Cosmos DB
                    document = {
                        "id": str(uuid.uuid4()),
                        "brand": brand,
                        "title": mention.get("title", ""),
                        "link": mention.get("link", ""),
                        "snippet": mention.get("snippet", ""),
                        "publishedAt": mention.get("publishedAt", dt.datetime.utcnow().isoformat() + "Z"),
                        "sentiment": sentiment.sentiment,
                        "sentimentScores": {
                            "positive": float(sentiment.confidence_scores.positive),
                            "neutral": float(sentiment.confidence_scores.neutral),
                            "negative": float(negative_score)
                        },
                        "piiDetected": pii_detected,
                        "piiEntities": [
                            {"text": entity.text, "category": entity.category}
                            for entity in pii.entities
                        ],
                        "riskScore": risk_score,
                        "createdAt": dt.datetime.utcnow().isoformat() + "Z"
                    }
                    
                    # Store in Cosmos DB
                    container.upsert_item(body=document)
                    processed_count += 1
                    
                except Exception as e:
                    print(f"Error processing mention {i + j}: {str(e)}")
                    continue
                    
        except Exception as e:
            print(f"Error processing batch starting at index {i}: {str(e)}")
            continue
    
    return processed_count

def main():
    """Main function to run the reputation monitoring pipeline."""
    try:
        print(f"Starting reputation monitoring for brand: {Config.BRAND}")
        
        # Step 1: Search for brand mentions
        print("Searching for brand mentions...")
        search_results = google_search(Config.BRAND, Config.SEARCH_RESULTS_PER_QUERY)
        
        if not search_results:
            print("No search results found.")
            return
            
        print(f"Found {len(search_results)} mentions to process...")
        
        # Step 2: Process and store mentions
        processed_count = process_and_store_mentions(Config.BRAND, search_results, container)
        
        print(f"Successfully processed and stored {processed_count} mentions in Cosmos DB.")
        
    except Exception as e:
        print(f"Error in main pipeline: {str(e)}")
        raise

if __name__ == "__main__":
    main()
