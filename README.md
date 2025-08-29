# Brand Reputation Monitor

A tool to monitor and analyze brand mentions across the web with sentiment analysis and risk assessment.

## Features

- **Web Search**: Automatically searches for brand mentions
- **Sentiment Analysis**: Analyzes sentiment of each mention
- **Risk Scoring**: Identifies potential reputation risks
- **Dashboard**: Interactive dashboard for data visualization
- **Daily Reports**: Automated daily summary generation

## Pipeline

1. **Data Collection** (`pipeline.py`)
   - Searches web for brand mentions using Google Custom Search API
   - Collects title, URL, and snippet for each result

2. **Data Processing** (`pipeline.py`)
   - Performs sentiment analysis using Azure Text Analytics
   - Identifies PII (Personally Identifiable Information)
   - Calculates risk scores based on sentiment and PII detection

3. **Data Storage**
   - Stores processed data in Azure Cosmos DB
   - Maintains historical records for trend analysis

4. **Visualization** (`dashboard.py`)
   - Streamlit-based dashboard for data exploration
   - Interactive charts and metrics
   - Filtering by date, sentiment, and risk score

5. **Reporting** (`summarize.py`)
   - Generates text-based summaries
   - Highlights key insights and potential issues

## Prerequisites

- Python 3.8+
- Azure account (for Cosmos DB and Text Analytics)
- Google Custom Search API key

## Setup

1. Clone the repository
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Create a `.env` file with your API keys:
   ```
   GOOGLE_API_KEY=your_google_api_key
   GOOGLE_CSE_ID=your_custom_search_engine_id
   AZURE_LANGUAGE_KEY=your_azure_language_key
   AZURE_LANGUAGE_ENDPOINT=your_azure_language_endpoint
   AZURE_COSMOS_ENDPOINT=your_cosmos_endpoint
   AZURE_COSMOS_KEY=your_cosmos_key
   BRAND=YourBrandName
   ```

## Usage

### Run the Dashboard
```bash
run_dashboard.bat
```

### Generate a Summary Report
```bash
python summarize.py --days 1 --risk 30
```

### Schedule Daily Collection (Windows)
1. Open Task Scheduler
2. Create a new task that runs `run_daily.ps1` daily

## Project Structure

- `dashboard.py`: Streamlit web dashboard
- `pipeline.py`: Data collection and processing
- `summarize.py`: Report generation
- `google_search.py`: Google search functionality
- `run_dashboard.bat`: Start the dashboard (Windows)
- `run_daily.ps1`: Script for daily data collection

## License

This project is for internal use only.
