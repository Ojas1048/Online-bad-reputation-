import os
from datetime import datetime, timedelta
from typing import List, Dict, Any
from dotenv import load_dotenv
from azure.cosmos import CosmosClient

# Load environment variables
load_dotenv()

# Configuration
class Config:
    # Azure Cosmos DB
    COSMOS_ENDPOINT = os.getenv("AZURE_COSMOS_ENDPOINT")
    COSMOS_KEY = os.getenv("AZURE_COSMOS_KEY")
    COSMOS_DB = "mentions"
    COSMOS_CONTAINER = "posts"
    
    # Summary settings
    DEFAULT_DAYS = 1
    RISK_THRESHOLD = 70

def get_cosmos_container():
    """Initialize and return the Cosmos DB container client."""
    client = CosmosClient(Config.COSMOS_ENDPOINT, credential=Config.COSMOS_KEY)
    database = client.get_database_client(Config.COSMOS_DB)
    return database.get_container_client(Config.COSMOS_CONTAINER)

def get_recent_mentions(days: int = None, risk_threshold: int = None) -> List[Dict[str, Any]]:
    """Retrieve recent mentions from Cosmos DB."""
    if days is None:
        days = Config.DEFAULT_DAYS
    if risk_threshold is None:
        risk_threshold = Config.RISK_THRESHOLD
    
    container = get_cosmos_container()
    
    # Calculate date range
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days)
    
    # Build query
    query = """
    SELECT c.id, c.title, c.link, c.sentiment, c.riskScore, c.piiDetected, c.publishedAt
    FROM c
    WHERE c.createdAt >= @start_date
    AND c.riskScore >= @risk_threshold
    ORDER BY c.riskScore DESC
    """
    
    params = [
        {"name": "@start_date", "value": start_date.isoformat() + "Z"},
        {"name": "@risk_threshold", "value": risk_threshold}
    ]
    
    # Execute query
    items = list(container.query_items(
        query=query,
        parameters=params,
        enable_cross_partition_query=True
    ))
    
    return items

def generate_summary(mentions: List[Dict[str, Any]]) -> str:
    """Generate a simple summary of the mentions."""
    if not mentions:
        return "No mentions found in the specified time period."
    
    # Count sentiment distribution
    sentiment_count = {"positive": 0, "neutral": 0, "negative": 0}
    high_risk_mentions = []
    
    for mention in mentions:
        sentiment = mention.get("sentiment", "neutral").lower()
        if sentiment in sentiment_count:
            sentiment_count[sentiment] += 1
            
        if mention.get("riskScore", 0) >= 70:  # High risk
            high_risk_mentions.append({
                "title": mention.get("title", "No title"),
                "sentiment": sentiment,
                "risk_score": mention.get("riskScore", 0),
                "pii_detected": mention.get("piiDetected", False),
                "source": mention.get("source", "Unknown")
            })
    
    # Generate summary text
    summary = ["# Brand Reputation Summary\n"]
    
    # Add sentiment summary
    summary.append("## Sentiment Analysis")
    for sentiment, count in sentiment_count.items():
        if count > 0:
            summary.append(f"- {sentiment.capitalize()}: {count} mentions")
    
    # Add high-risk mentions
    if high_risk_mentions:
        summary.append("\n## High-Risk Mentions")
        for i, mention in enumerate(high_risk_mentions[:10], 1):  # Limit to top 10
            summary.append(
                f"{i}. {mention['title']}\n"
                f"   - Sentiment: {mention['sentiment'].capitalize()}\n"
                f"   - Risk Score: {mention['risk_score']}\n"
                f"   - PII Detected: {'Yes' if mention['pii_detected'] else 'No'}\n"
                f"   - Source: {mention['source']}"
            )
    else:
        summary.append("\n## No high-risk mentions found.")
    
    # Add recommendations based on sentiment
    if sentiment_count["negative"] > 0:
        summary.append("\n## Recommendations")
        summary.append("- Consider addressing negative feedback in customer communications")
        if any(m["pii_detected"] for m in high_risk_mentions):
            summary.append("- Review and address any PII exposure concerns")
    
    return "\n".join(summary)

def main(days: int = None, risk_threshold: int = None):
    """Main function to generate and display the summary."""
    try:
        print(f"Fetching mentions from the last {days or Config.DEFAULT_DAYS} days with risk >= {risk_threshold or Config.RISK_THRESHOLD}...")
        
        # Get mentions from Cosmos DB
        mentions = get_recent_mentions(days, risk_threshold)
        
        if not mentions:
            print("No mentions found matching the criteria.")
            return
        
        print(f"Found {len(mentions)} mentions. Generating summary...\n")
        
        # Generate and display summary
        summary = generate_summary(mentions)
        print("\n" + "="*80)
        print("REPUTATION MONITORING SUMMARY")
        print("="*80)
        print(summary)
        print("="*80)
        
        # Save to file
        output_file = f"summary_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.txt"
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(summary)
        print(f"\nSummary saved to {output_file}")
        
    except Exception as e:
        print(f"Error generating summary: {str(e)}")
        raise

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate a summary of brand mentions with risk analysis.")
    parser.add_argument("--days", type=int, help="Number of days to look back (default: 1)")
    parser.add_argument("--risk", type=int, help=f"Minimum risk score to include (default: {Config.RISK_THRESHOLD})")
    
    args = parser.parse_args()
    
    main(days=args.days, risk_threshold=args.risk)
