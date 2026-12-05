"""
VÉLØ Oracle 2.0 - Data Processing Pipeline
===========================================

ETL (Extract, Transform, Load) pipeline for processing racing data.
Handles data from multiple sources:
- Historical CSV files (Kaggle datasets)
- Betfair API (live market data)
- The Racing API (historical statistics)
- rpscrape (daily racecards)

Transforms raw data into ML-ready features.

Author: VÉLØ Oracle Team
Version: 2.0.0
"""

import os
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import pandas as pd
import numpy as np

from .db_connector import VeloDatabase

logger = logging.getLogger(__name__)


class DataPipeline:
    """
    Main data processing pipeline for VÉLØ Oracle.
    
    Handles ETL operations and feature engineering.
    """
    
    def __init__(self, db: VeloDatabase = None):
        """
        Initialize data pipeline.
        
        Args:
            db: Database connector instance
        """
        self.db = db or VeloDatabase()
        logger.info("DataPipeline initialized")
    
    # ========================================================================
    # EXTRACT - Load data from various sources
    # ========================================================================
    
    def load_historical_csv(self, csv_path: str, table_name: str = 'racing_data') -> int:
        """
        Load historical racing data from CSV into database.
        
        Args:
            csv_path: Path to CSV file
            table_name: Target database table
            
        Returns:
            Number of rows loaded
        """
        logger.info(f"Loading CSV: {csv_path}")
        
        try:
            # Read CSV
            df = pd.read_csv(csv_path)
            
            # Clean column names (lowercase, no spaces)
            df.columns = df.columns.str.lower().str.replace(' ', '_')
            
            # Convert date columns
            if 'date' in df.columns:
                df['date'] = pd.to_datetime(df['date'], errors='coerce')
            
            # Load to database using pandas
            from sqlalchemy import create_engine
            engine = self.db.engine
            
            rows_loaded = df.to_sql(
                table_name,
                engine,
                if_exists='append',
                index=False,
                method='multi',
                chunksize=1000
            )
            
            logger.info(f"✓ Loaded {len(df)} rows from {csv_path}")
            return len(df)
            
        except Exception as e:
            logger.error(f"Error loading CSV: {e}")
            return 0
    
    def extract_betfair_data(self, market_id: str) -> Dict:
        """
        Extract data from Betfair API for a specific market.
        
        Args:
            market_id: Betfair market ID
            
        Returns:
            Dict containing market and odds data
        """
        from ..integrations.betfair_api import BetfairAPIClient
        
        client = BetfairAPIClient()
        
        if not client.login():
            logger.error("Failed to login to Betfair")
            return {}
        
        try:
            # Get market odds
            market_data = client.get_market_odds(market_id)
            
            # Get market catalog info
            markets = client.get_horse_racing_markets(hours_ahead=24)
            market_info = next((m for m in markets if m['marketId'] == market_id), None)
            
            return {
                'market_info': market_info,
                'market_data': market_data
            }
            
        finally:
            client.logout()
    
    def extract_racing_api_data(self, date: str, country: str = 'GB') -> List[Dict]:
        """
        Extract historical data from The Racing API.
        
        Args:
            date: Date in YYYY-MM-DD format
            country: Country code
            
        Returns:
            List of race results
        """
        from ..integrations.racing_api import RacingAPIClient
        
        client = RacingAPIClient()
        return client.get_race_results(date, country)
    
    # ========================================================================
    # TRANSFORM - Feature engineering and data preparation
    # ========================================================================
    
    def engineer_features(self, race_data: pd.DataFrame) -> pd.DataFrame:
        """
        Engineer ML features from raw race data.
        
        This is where we create the 130+ variables for the Benter model.
        
        Args:
            race_data: DataFrame with raw race data
            
        Returns:
            DataFrame with engineered features
        """
        logger.info("Engineering features...")
        
        df = race_data.copy()
        
        # ====================================================================
        # BASIC FEATURES
        # ====================================================================
        
        # Convert odds to decimal
        df['decimal_odds'] = df['sp'].apply(self._convert_odds_to_decimal)
        
        # Days since last run
        if 'last_run_date' in df.columns:
            df['days_since_last_run'] = (
                pd.to_datetime(df['date']) - pd.to_datetime(df['last_run_date'])
            ).dt.days
        
        # Age category
        if 'age' in df.columns:
            df['age_category'] = pd.cut(
                df['age'],
                bins=[0, 3, 5, 8, 100],
                labels=['young', 'prime', 'mature', 'veteran']
            )
        
        # ====================================================================
        # FORM FEATURES
        # ====================================================================
        
        # Recent form score (positions in last 3 runs)
        # This would require historical lookup - simplified here
        df['recent_form_score'] = 0  # Placeholder
        
        # Win percentage (from historical data)
        df['career_win_pct'] = 0  # Placeholder
        
        # Place percentage
        df['career_place_pct'] = 0  # Placeholder
        
        # ====================================================================
        # COURSE & DISTANCE FEATURES
        # ====================================================================
        
        # Course/distance win rate
        df['course_distance_win_rate'] = 0  # Placeholder
        
        # Distance category
        if 'dist' in df.columns:
            df['distance_category'] = df['dist'].apply(self._categorize_distance)
        
        # ====================================================================
        # JOCKEY & TRAINER FEATURES
        # ====================================================================
        
        # Jockey strike rate (last 30 days)
        df['jockey_strike_rate'] = 0  # Placeholder
        
        # Trainer strike rate (last 30 days)
        df['trainer_strike_rate'] = 0  # Placeholder
        
        # Jockey/trainer combo win rate
        df['combo_win_rate'] = 0  # Placeholder
        
        # ====================================================================
        # MARKET FEATURES
        # ====================================================================
        
        # Market rank (based on odds)
        if 'decimal_odds' in df.columns:
            df['market_rank'] = df.groupby('race_id')['decimal_odds'].rank()
        
        # Favorite indicator
        df['is_favorite'] = df['market_rank'] == 1
        
        # ====================================================================
        # PACE FEATURES
        # ====================================================================
        
        # Early speed indicator (from sectionals if available)
        df['early_speed_rating'] = 0  # Placeholder
        
        # Finishing speed rating
        df['finishing_speed_rating'] = 0  # Placeholder
        
        # ====================================================================
        # GOING FEATURES
        # ====================================================================
        
        # Going preference score
        df['going_preference_score'] = 0  # Placeholder
        
        # Going category
        if 'going' in df.columns:
            df['going_category'] = df['going'].apply(self._categorize_going)
        
        # ====================================================================
        # WEIGHT FEATURES
        # ====================================================================
        
        # Weight carried (converted to kg)
        if 'wgt' in df.columns:
            df['weight_kg'] = df['wgt'].apply(self._convert_weight_to_kg)
        
        # Weight vs average for race
        if 'weight_kg' in df.columns:
            df['weight_vs_avg'] = df.groupby('race_id')['weight_kg'].transform(
                lambda x: x - x.mean()
            )
        
        # ====================================================================
        # DRAW FEATURES
        # ====================================================================
        
        # Draw advantage score (course-specific)
        df['draw_advantage'] = 0  # Placeholder
        
        # ====================================================================
        # CLASS FEATURES
        # ====================================================================
        
        # Class drop/rise indicator
        df['class_movement'] = 0  # Placeholder
        
        # Official rating vs race average
        if 'official_rating' in df.columns:
            df['rating_vs_avg'] = df.groupby('race_id')['official_rating'].transform(
                lambda x: x - x.mean()
            )
        
        logger.info(f"✓ Engineered {len(df.columns)} features")
        return df
    
    def _convert_odds_to_decimal(self, odds_str: str) -> float:
        """Convert fractional odds to decimal."""
        if pd.isna(odds_str) or odds_str == '':
            return 0.0
        
        try:
            # Handle formats like "5/1", "11/4", "Evens", "10/11F"
            odds_str = str(odds_str).strip().upper()
            
            # Remove favorite indicator
            odds_str = odds_str.replace('F', '').replace('J', '').strip()
            
            if odds_str == 'EVENS' or odds_str == 'EVS':
                return 2.0
            
            if '/' in odds_str:
                num, denom = odds_str.split('/')
                return (float(num) / float(denom)) + 1.0
            
            # Already decimal
            return float(odds_str)
            
        except Exception as e:
            logger.warning('Unexpected error in _convert_odds_to_decimal: %s', e, exc_info=True)
            return 0.0
    
    def _categorize_distance(self, distance: str) -> str:
        """Categorize race distance."""
        # Convert to meters if needed
        # Simplified - would need proper conversion
        return 'middle'  # Placeholder
    
    def _categorize_going(self, going: str) -> str:
        """Categorize going conditions."""
        if pd.isna(going):
            return 'unknown'
        
        going = str(going).lower()
        
        if 'firm' in going:
            return 'firm'
        elif 'good' in going:
            return 'good'
        elif 'soft' in going:
            return 'soft'
        elif 'heavy' in going:
            return 'heavy'
        else:
            return 'standard'
    
    def _convert_weight_to_kg(self, weight_str: str) -> float:
        """Convert weight string to kg."""
        if pd.isna(weight_str):
            return 0.0
        
        try:
            # Handle formats like "9-7" (9 stone 7 pounds)
            weight_str = str(weight_str).strip()
            
            if '-' in weight_str:
                stone, pounds = weight_str.split('-')
                total_pounds = (int(stone) * 14) + int(pounds)
                return round(total_pounds * 0.453592, 2)
            
            # Already in kg or pounds
            value = float(weight_str)
            # Heuristic: if > 100, assume kg; otherwise assume pounds
            if value > 100:
                return value
            return round(value * 0.453592, 2)
            
        except Exception as e:
            logger.warning('Unexpected error in _convert_weight_to_kg: %s', e, exc_info=True)
            return 0.0