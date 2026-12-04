"""Fetching and cleaning market data from yfinance.

Every fetch is per ticker and never raises: missing pieces come back as NaN
(fundamentals) or an empty Series (prices), with a human-readable message in
``CompanyData.errors``, so one bad ticker cannot kill a run.

Caching: ``Ticker.info`` is fetched once per ticker and reused for every
field. Cross-run caching is left to the front end (the dashboard wraps
``fetch_universe`` in ``st.cache_data``), so this module has no Streamlit
dependency.
"""

import math
import time
from dataclasses import dataclass, field

import pandas as pd
import yfinance as yf

import config


@dataclass
class CompanyData:
    ticker: str
    name: str
    close: pd.Series                 # dividend/split-adjusted daily closes, NaN dropped; may be empty
    price_close: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
                                     # unadjusted daily closes (price only, no dividends)
    market_cap: float = math.nan
    dividend_yield: float = math.nan  # already in percent (1.72 == 1.72%)
    trailing_pe: float = math.nan
    errors: list = field(default_factory=list)


def to_float(value):
    """Coerce a Yahoo field to float; missing, non-numeric or non-finite -> NaN."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return math.nan
    return value if math.isfinite(value) else math.nan


def _positive_or_nan(value):
    value = to_float(value)
    return value if value > 0 else math.nan


def _fetch_info(stock, retries=config.INFO_RETRIES):
    """Fetch Ticker.info once, retrying transient failures. Returns {} on failure."""
    last_exc = None
    for attempt in range(retries):
        try:
            return stock.info or {}
        except Exception as exc:  # yfinance raises a variety of errors here
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"company info unavailable: {last_exc}")


def _fetch_closes(stock, period):
    """Return (adjusted, unadjusted) close series from a single request.

    Adjusted closes fold dividends back into the price, so returns computed
    from them are total returns; unadjusted closes give price-only returns.
    """
    empty = pd.Series(dtype=float)
    history = stock.history(period=period, auto_adjust=False)
    if history is None or history.empty or "Close" not in history:
        return empty, empty
    price = history["Close"].dropna()
    adjusted = history["Adj Close"].dropna() if "Adj Close" in history else price
    return adjusted, price


def _market_cap(stock, info):
    """fast_info first (cheaper, rarely None), then info, then shares * price.
    A zero or missing value is NaN, never 0."""
    try:
        cap = _positive_or_nan(stock.fast_info.get("marketCap"))
        if not math.isnan(cap):
            return cap
    except Exception:
        pass

    cap = _positive_or_nan(info.get("marketCap"))
    if not math.isnan(cap):
        return cap

    shares = _positive_or_nan(info.get("sharesOutstanding"))
    try:
        price = _positive_or_nan(stock.fast_info.get("lastPrice"))
    except Exception:
        price = math.nan
    return shares * price  # NaN if either is missing


def fetch_company(ticker, name, period=config.LOOKBACK_PERIOD):
    """Fetch prices and fundamentals for one ticker. Never raises."""
    stock = yf.Ticker(ticker)
    data = CompanyData(ticker=ticker, name=name, close=pd.Series(dtype=float))

    try:
        data.close, data.price_close = _fetch_closes(stock, period)
    except Exception as exc:
        data.errors.append(f"price history unavailable: {exc}")
    if len(data.close) < 2 and not data.errors:
        data.errors.append("no usable price history returned")

    try:
        info = _fetch_info(stock)
    except Exception as exc:
        data.errors.append(str(exc))
        info = {}

    data.market_cap = _market_cap(stock, info)
    # yfinance >= 0.2.54 returns dividendYield already in percent; verified
    # against dividendRate / previousClose. Do not multiply by 100.
    data.dividend_yield = to_float(info.get("dividendYield"))
    data.trailing_pe = to_float(info.get("trailingPE"))
    return data


def fetch_universe(companies=None, period=config.LOOKBACK_PERIOD,
                   delay=config.FETCH_DELAY_SECONDS):
    """Fetch every company in the universe; returns a list of CompanyData."""
    companies = config.COMPANIES if companies is None else companies
    results = []
    for i, (ticker, name) in enumerate(companies.items()):
        if i and delay:
            time.sleep(delay)
        results.append(fetch_company(ticker, name, period))
    return results


def aligned_prices(universe):
    """Close prices as one DataFrame (columns = company names) on a common
    date index: only dates on which every company with data traded.

    Tickers trade on different calendars (e.g. RHHBY is an OTC ADR), and a
    plain outer join leaves gaps. Companies with no usable history are left
    out rather than collapsing the index to nothing.
    """
    series = {c.name: c.close for c in universe if len(c.close) >= 2}
    if not series:
        return pd.DataFrame()
    return pd.DataFrame(series).dropna(how="any")


def normalize(prices):
    """Index each column to 100 at the first row."""
    if prices.empty:
        return prices
    return prices / prices.iloc[0] * 100
