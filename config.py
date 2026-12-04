"""Shared configuration for PharmaPulse."""

# Ticker -> display name. This is the full universe the PharmaPulse Score
# is computed across.
COMPANIES = {
    "AZN": "AstraZeneca",
    "LLY": "Eli Lilly",
    "RHHBY": "Roche",
    "SNY": "Sanofi",
    "GSK": "GSK",
}

# Lookback window passed to yfinance's Ticker.history(period=...).
LOOKBACK_PERIOD = "1y"
LOOKBACK_LABEL = "1-Year"  # human-readable form of LOOKBACK_PERIOD, for titles

# Used to annualise daily volatility.
TRADING_DAYS_PER_YEAR = 252

# Pause between tickers when fetching, to avoid Yahoo rate limits.
FETCH_DELAY_SECONDS = 1.0

# Retries for Ticker.info, which fails transiently more often than history.
INFO_RETRIES = 3

# PharmaPulse Score component weights. Must sum to 1.0.
# See scoring.py for how each component is computed.
SCORE_WEIGHTS = {
    "Price Return Score": 0.40,    # trailing price-only return, higher is better
    "Low Volatility Score": 0.30,  # annualised volatility, lower is better
    "Dividend Score": 0.15,        # dividend yield, higher is better (dividends count here only)
    "P/E Score": 0.15,             # trailing P/E, lower is better
}
