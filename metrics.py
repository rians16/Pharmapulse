"""Per-company metrics. Every function is NaN-safe: missing or insufficient
input yields NaN, never 0 and never an exception."""

import math

import pandas as pd

import config

METRIC_COLUMNS = [
    "Company", "Ticker", "Price Return %", "Dividend Return %", "Total Return %",
    "Volatility %", "Risk Score", "Market Cap", "Dividend Yield %", "P/E Ratio",
]


def total_return_pct(close):
    """Percent change from first to last value of a close series."""
    if len(close) < 2 or not close.iloc[0]:
        return math.nan
    return (close.iloc[-1] - close.iloc[0]) / close.iloc[0] * 100


def annualized_volatility_pct(close, periods=config.TRADING_DAYS_PER_YEAR):
    """Standard deviation of daily returns, annualised, in percent."""
    if len(close) < 3:  # need at least 2 daily returns for a std
        return math.nan
    vol = close.pct_change().std() * math.sqrt(periods) * 100
    return float(vol) if pd.notna(vol) else math.nan


def risk_adjusted_return(return_pct, volatility_pct):
    """Return per unit of volatility (a Sharpe-like ratio, no risk-free rate)."""
    if math.isnan(return_pct) or math.isnan(volatility_pct) or volatility_pct == 0:
        return math.nan
    return return_pct / volatility_pct


def company_metrics(company):
    """Metric row for one data.CompanyData.

    Total return uses dividend-adjusted closes; price return uses unadjusted
    closes; dividend return is the difference (the part of total return that
    came from dividends). Volatility and the risk score use adjusted closes,
    so ex-dividend price drops are not counted as losses.
    """
    total = total_return_pct(company.close)
    price = total_return_pct(company.price_close)
    vol = annualized_volatility_pct(company.close)
    return {
        "Company": company.name,
        "Ticker": company.ticker,
        "Price Return %": price,
        "Dividend Return %": total - price,  # NaN if either is NaN
        "Total Return %": total,
        "Volatility %": vol,
        "Risk Score": risk_adjusted_return(total, vol),
        "Market Cap": company.market_cap,
        "Dividend Yield %": company.dividend_yield,
        "P/E Ratio": company.trailing_pe,
    }


def metrics_table(universe):
    """DataFrame of metrics, one row per company, in universe order."""
    return pd.DataFrame(
        [company_metrics(c) for c in universe], columns=METRIC_COLUMNS
    )
