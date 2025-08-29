import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
from azure.cosmos import CosmosClient
import os
import re
from urllib.parse import urlparse
from collections import defaultdict, Counter
import matplotlib.pyplot as plt
from wordcloud import WordCloud
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Page config
st.set_page_config(
    page_title="Brand Reputation Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize Cosmos DB client
@st.cache_resource
def get_cosmos_container():
    try:
        client = CosmosClient(
            os.getenv("AZURE_COSMOS_ENDPOINT"),
            credential=os.getenv("AZURE_COSMOS_KEY")
        )
        db = client.get_database_client("mentions")
        return db.get_container_client("posts")
    except Exception as e:
        st.error(f"Error connecting to Cosmos DB: {str(e)}")
        return None

def get_mentions(days: int = 7):
    """Retrieve mentions from Cosmos DB for the specified number of days."""
    container = get_cosmos_container()
    if not container:
        return []
    
    query = """
    SELECT * FROM c 
    WHERE c.createdAt >= @start_date
    ORDER BY c.createdAt DESC
    """
    
    start_date = (datetime.utcnow() - timedelta(days=days)).isoformat() + "Z"
    
    items = list(container.query_items(
        query=query,
        parameters=[{"name": "@start_date", "value": start_date}],
        enable_cross_partition_query=True
    ))
    
    return items

def delete_mention_by_title(title_to_delete):
    """Delete a specific mention by title"""
    container = get_cosmos_container()
    if not container:
        return False, "Failed to connect to database"
    
    try:
        # Find documents with matching title
        items = list(container.query_items(
            query="SELECT c.id, c._self FROM c WHERE CONTAINS(LOWER(c.title), @title_lower)",
            parameters=[{"name": "@title_lower", "value": title_to_delete.lower()}],
            enable_cross_partition_query=True
        ))
        
        if not items:
            return False, "No matching mentions found"
            
        # Delete matching documents
        deleted_count = 0
        for item in items:
            try:
                container.delete_item(item=item['id'], partition_key=item['id'])
                deleted_count += 1
            except Exception as delete_error:
                if "NotFound" in str(delete_error):
                    continue  # Item already deleted, skip
                raise delete_error
                
        if deleted_count > 0:
            return True, f"Successfully deleted {deleted_count} mention(s)"
        return False, "No mentions were deleted (they may have been already removed)"
        
    except Exception as e:
        error_msg = f"Error deleting mention: {str(e)}"
        if "NotFound" in str(e):
            return False, "Mention not found (it may have been already removed)"
        return False, error_msg

def clear_all_mentions():
    """Delete all mentions from the database"""
    container = get_cosmos_container()
    if not container:
        return False
    
    try:
        # Query all documents
        items = list(container.query_items(
            query="SELECT c.id, c._self FROM c",
            enable_cross_partition_query=True
        ))
        
        # Delete each document
        for item in items:
            container.delete_item(item=item['id'], partition_key=item['id'])
            
        return True
    except Exception as e:
        st.error(f"Error clearing mentions: {str(e)}")
        return False

def extract_domain(url):
    """Extract domain from URL"""
    try:
        domain = urlparse(url).netloc
        # Remove www. if present
        if domain.startswith('www.'):
            domain = domain[4:]
        return domain
    except:
        return url

def main():
    st.title("📊 Brand Reputation Dashboard")
    st.caption("Analyzing online mentions and sentiment trends")
    
    # Sidebar filters
    st.sidebar.header("Filters")
    days = st.sidebar.slider("Show data from last (days):", 1, 30, 7)
    min_risk = st.sidebar.slider("Minimum Risk Score:", 0, 100, 50)
    
    # Add clear buttons
    with st.sidebar.expander("⚠️ Delete Mentions"):
        # Delete specific mention
        st.write("Delete specific mention:")
        mention_to_delete = st.text_input("Enter title to delete", "")
        if mention_to_delete and st.button("🗑️ Delete This Mention"):
            success, message = delete_mention_by_title(mention_to_delete)
            if success:
                st.success(message)
                st.experimental_rerun()
            else:
                st.warning(message)
        
        # Clear all button
        st.write("---")
        st.write("Danger Zone:")
        if st.button("🚮 Clear ALL Mentions", help="WARNING: This will delete ALL mention history"):
            if clear_all_mentions():
                st.success("All mentions have been cleared!")
                st.experimental_rerun()
    
    # Sentiment filter
    sentiment_options = ["All", "positive", "neutral", "negative"]
    selected_sentiment = st.sidebar.selectbox("Sentiment:", sentiment_options)
    
    # Get data
    mentions = get_mentions(days)
    
    if not mentions:
        st.warning("No data found for the selected filters.")
        return
    
    # Convert to DataFrame
    df = pd.DataFrame(mentions)
    
    # Apply filters
    df = df[df['riskScore'] >= min_risk]
    if selected_sentiment != "All":
        df = df[df['sentiment'] == selected_sentiment]
    
    # Display metrics with better formatting
    st.subheader("📊 Key Metrics")
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Total Mentions", len(df), 
                 help="Total number of mentions found in the selected period")
    
    with col2:
        avg_risk = df['riskScore'].mean()
        risk_color = "red" if avg_risk > 70 else "orange" if avg_risk > 40 else "green"
        st.metric("Avg Risk Score", 
                 f"{avg_risk:.1f}",
                 delta_color="off",
                 help="Average risk score (0-100) of all mentions")
    
    with col3:
        pii_count = df['piiDetected'].sum()
        st.metric("PII Detected", 
                 f"{pii_count}",
                 "⚠️ High Risk" if pii_count > 0 else "✅ All Clear",
                 help="Number of mentions containing Personally Identifiable Information")
    
    with col4:
        sentiment_dist = df['sentiment'].value_counts(normalize=True) * 100
        pos_pct = sentiment_dist.get('positive', 0)
        st.metric("Positive Sentiment", 
                 f"{pos_pct:.1f}%",
                 help="Percentage of mentions with positive sentiment")
    
    st.markdown("---")
    
    # Sentiment distribution with better visualization
    st.subheader("📈 Sentiment Analysis")
    
    # Sentiment over time
    try:
        df['date'] = pd.to_datetime(df['createdAt']).dt.date
        sentiment_over_time = df.groupby(['date', 'sentiment']).size().unstack(fill_value=0)
        
        fig_time = px.area(
            sentiment_over_time,
            title="Sentiment Trend Over Time",
            labels={'value': 'Number of Mentions', 'date': 'Date'},
            color_discrete_map={
                'positive': '#2ecc71',
                'neutral': '#3498db',
                'negative': '#e74c3c'
            }
        )
        fig_time.update_layout(
            hovermode='x unified',
            legend_title_text='Sentiment',
            xaxis_title='Date',
            yaxis_title='Number of Mentions'
        )
        st.plotly_chart(fig_time, use_container_width=True)
        
    except Exception as e:
        st.warning(f"Could not generate time series: {str(e)}")
    
    # Sentiment distribution pie chart
    col1, col2 = st.columns(2)
    
    with col1:
        sentiment_counts = df['sentiment'].value_counts().reset_index()
        sentiment_counts.columns = ['Sentiment', 'Count']
        
        fig_pie = px.pie(
            sentiment_counts, 
            values='Count', 
            names='Sentiment',
            color='Sentiment',
            color_discrete_map={
                'positive': '#2ecc71',
                'neutral': '#3498db',
                'negative': '#e74c3c'
            },
            hole=0.4,
            title="Overall Sentiment Distribution"
        )
        fig_pie.update_traces(
            textposition='inside',
            textinfo='percent+label+value',
            hovertemplate='%{label}: %{value} (%{percent})<extra></extra>',
            textfont_size=14
        )
        st.plotly_chart(fig_pie, use_container_width=True)
    
    # Risk score distribution
    with col2:
        fig_risk = px.histogram(
            df,
            x='riskScore',
            nbins=20,
            title="Risk Score Distribution",
            labels={'riskScore': 'Risk Score', 'count': 'Number of Mentions'},
            color_discrete_sequence=['#e74c3c']
        )
        fig_risk.update_layout(
            xaxis_title="Risk Score (0-100)",
            yaxis_title="Number of Mentions",
            showlegend=False,
            xaxis=dict(range=[0, 100])
        )
        # Add vertical lines for risk thresholds
        for threshold, color in [(40, 'orange'), (70, 'red')]:
            fig_risk.add_vline(
                x=threshold, 
                line_dash="dash", 
                line_color=color,
                opacity=0.5,
                annotation_text=f"{threshold}%"
            )
        st.plotly_chart(fig_risk, use_container_width=True)
    
    # Add source analysis section if source data is available
    if 'source' in df.columns:
        st.markdown("---")
        st.subheader("🌐 Source Analysis")
        
        # Top sources by mention count
        source_counts = df['source'].value_counts().reset_index()
        source_counts.columns = ['Source', 'Mentions']
        
        # Limit to top 10 sources for better visualization
        top_sources = source_counts.head(10)
        
        fig_sources = px.bar(
            top_sources,
            x='Source',
            y='Mentions',
            title='Top 10 Sources by Number of Mentions',
            color='Mentions',
            color_continuous_scale='Viridis'
        )
        fig_sources.update_layout(
            xaxis_title="Source",
            yaxis_title="Number of Mentions",
            coloraxis_showscale=False
        )
        st.plotly_chart(fig_sources, use_container_width=True)
        
        # Sentiment by source
        try:
            source_sentiment = df.groupby(['source', 'sentiment']).size().unstack(fill_value=0)
            source_sentiment_pct = source_sentiment.div(source_sentiment.sum(axis=1), axis=0) * 100
            
            # Sort by total mentions
            source_sentiment['total'] = source_sentiment.sum(axis=1)
            source_sentiment = source_sentiment.sort_values('total', ascending=False).drop('total', axis=1)
            
            # Take top 10 sources
            top_sources_sentiment = source_sentiment.head(10)
            
            fig_source_sentiment = px.bar(
                top_sources_sentiment,
                title='Sentiment Distribution by Top Sources',
                labels={'value': 'Number of Mentions', 'source': 'Source'},
                color_discrete_map={
                    'positive': '#2ecc71',
                    'neutral': '#3498db',
                    'negative': '#e74c3c'
                }
            )
            
            fig_source_sentiment.update_layout(
                barmode='stack',
                xaxis_title="Source",
                yaxis_title="Number of Mentions",
                legend_title="Sentiment"
            )
            
            st.plotly_chart(fig_source_sentiment, use_container_width=True)
            
        except Exception as e:
            st.warning(f"Could not generate source sentiment analysis: {str(e)}")
    
    # Recent mentions section removed as requested
    df['source'] = df['link'].apply(extract_domain)
    
    # 1. Sentiment Trends Over Time
    st.subheader("📈 Sentiment Trends")
    
    # Group by date and sentiment
    sentiment_over_time = df.groupby(['date', 'sentiment']).size().unstack(fill_value=0)
    
    # Plot sentiment trends
    fig_trend = px.area(
        sentiment_over_time, 
        title="Sentiment Over Time",
        labels={'value': 'Number of Mentions', 'date': 'Date'},
        color_discrete_map={
            'positive': '#2ecc71',
            'neutral': '#3498db',
            'negative': '#e74c3c'
        }
    )
    fig_trend.update_layout(showlegend=True, legend_title='Sentiment')
    st.plotly_chart(fig_trend, use_container_width=True)
    
    # 2. Source Analysis
    st.subheader("🌐 Top Sources")
    
    try:
        # Group by source and sentiment
        source_analysis = df.groupby(['source', 'sentiment']).size().unstack(fill_value=0)
        
        # Ensure we have all sentiment columns
        for sentiment in ['positive', 'neutral', 'negative']:
            if sentiment not in source_analysis.columns:
                source_analysis[sentiment] = 0
        
        # Get top 10 sources by total mentions
        source_analysis['total'] = source_analysis.sum(axis=1)
        top_sources = source_analysis.nlargest(10, 'total')
        
        # Create a horizontal stacked bar chart
        fig_sources = px.bar(
            top_sources.reset_index(),
            x=['negative', 'neutral', 'positive'],
            y='source',
            orientation='h',
            title="Top Sources by Sentiment",
            labels={'value': 'Number of Mentions', 'variable': 'Sentiment', 'source': 'Source'},
            color_discrete_map={
                'positive': '#2ecc71',
                'neutral': '#3498db',
                'negative': '#e74c3c'
            }
        )
        fig_sources.update_layout(barmode='stack')
        st.plotly_chart(fig_sources, use_container_width=True)
        
    except Exception as e:
        st.warning(f"Could not generate source analysis: {str(e)}")
        st.write("Sample data for debugging:")
        st.write(df[['source', 'sentiment']].head())
    
    # 3. Sentiment Distribution by Source
    st.subheader("Sentiment by Source")
    
    try:
        # Group by source and sentiment
        source_analysis = df.groupby(['source', 'sentiment']).size().unstack(fill_value=0)
        
        # Calculate percentages
        source_analysis_pct = source_analysis.div(source_analysis.sum(axis=1), axis=0) * 100
        
        # Create a horizontal stacked bar chart
        fig_source = px.bar(
            source_analysis,
            orientation='h',
            title='Sentiment Distribution by Source',
            labels={'value': 'Number of Mentions', 'source': 'Source'},
            color_discrete_map={
                'positive': '#2ecc71',
                'neutral': '#3498db',
                'negative': '#e74c3c'
            }
        )
        
        # Update layout for better readability
        fig_source.update_layout(
            barmode='stack',
            height=400,
            legend_title_text='Sentiment',
            xaxis_title='Number of Mentions',
            yaxis_title='Source',
            yaxis={'categoryorder': 'total ascending'}
        )
        
        st.plotly_chart(fig_source, use_container_width=True)
        
        # Add a grouped bar chart for percentage view
        st.subheader("Sentiment Percentage by Source")
        
        # Create a new figure for percentage view
        fig_sentiment = go.Figure()
        
        # Add a bar for each sentiment
        for sentiment, color in [('positive', '#2ecc71'), ('neutral', '#3498db'), ('negative', '#e74c3c')]:
            if sentiment in source_analysis.columns:
                fig_sentiment.add_trace(go.Bar(
                    x=source_analysis_pct.index,
                    y=source_analysis_pct[sentiment],
                    name=sentiment.capitalize(),
                    marker_color=color,
                    text=source_analysis_pct[sentiment].round(1).astype(str) + '%',
                    textposition='auto'
                ))
        
        fig_sentiment.update_layout(
            barmode='group',
            xaxis_title="Source",
            yaxis_title="Percentage of Mentions",
            legend_title="Sentiment"
        )
        st.plotly_chart(fig_sentiment, use_container_width=True)
        
    except Exception as e:
        st.warning(f"Could not generate sentiment distribution: {str(e)}")
        st.write("Sample source data for debugging:", source_analysis.head() if 'source_analysis' in locals() else "No source data available")

if __name__ == "__main__":
    main()
