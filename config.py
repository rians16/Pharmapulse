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

# --------------------------------------------------
# Clinical pipeline (ClinicalTrials.gov API v2)
# --------------------------------------------------
# Spec: https://clinicaltrials.gov/api/oas/v2 (linked from
# https://clinicaltrials.gov/data-api/api). No API key is needed.

CTGOV_API_BASE = "https://clinicaltrials.gov/api/v2"

# Pause between every API request, including successive pages.
CTGOV_REQUEST_DELAY_SECONDS = 0.5

# Studies per page; the API coerces anything above 1000 down to 1000.
CTGOV_PAGE_SIZE = 1000

# Retries for transient failures (429 / 5xx / network errors).
CTGOV_RETRIES = 4

CTGOV_TIMEOUT_SECONDS = 60

# Keep only trials with at least one site in these countries (names as they
# appear in the LocationCountry field). Trials that list no locations at all
# are excluded too. Set to None to disable the filter.
CTGOV_LOCATION_COUNTRIES = ["United States", "Canada", "Mexico"]

# Sections requested from /studies when building the trial cache. The
# results and document sections (~70% of the payload) are not used by the
# pipeline. None requests every field.
CTGOV_FETCH_FIELDS = ["protocolSection", "derivedSection", "hasResults"]
