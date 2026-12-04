"""The PharmaPulse Score.

A transparent, backward-looking heuristic over trailing 1-year data. It is
NOT a forecast and says nothing about future returns.

Method
------
Each component is min-max scaled to 0-100 across the FULL company universe
(not just a user's selection), so a company's score does not depend on what
else is being viewed. Min-max handles negative values: the best company on a
component gets 100, the worst 0, linear in between.

Return is counted once. An earlier version also included return / volatility
as a "risk" component on top of a separate return component, which
double-weighted return. The risk component is now volatility alone (lower is
better), keeping return and risk as independent inputs.

Dividends are counted once. The return component uses PRICE return
(unadjusted closes); dividends enter only through the Dividend Score.
Using dividend-adjusted total return there would reward dividends twice.

Companies missing any component are not scored rather than having the gap
treated as 0. A non-positive P/E is treated as missing, since P/E is not
meaningful for loss-making companies.
"""

import math

import pandas as pd

import config


def _min_max(series, higher_is_better=True):
    """Scale to 0-100 across the universe; NaN stays NaN.

    If every valid value is identical there is no spread to rank on, so all
    of them get a neutral 50.
    """
    lo, hi = series.min(), series.max()
    if pd.isna(lo) or hi == lo:
        return series.where(series.isna(), 50.0)
    scaled = (series - lo) / (hi - lo) * 100
    return scaled if higher_is_better else 100 - scaled


def component_scores(metrics_df):
    """Add the four 0-100 component score columns to a copy of metrics_df."""
    df = metrics_df.copy()
    pe = df["P/E Ratio"].where(df["P/E Ratio"] > 0)

    df["Price Return Score"] = _min_max(df["Price Return %"])
    df["Low Volatility Score"] = _min_max(df["Volatility %"], higher_is_better=False)
    df["Dividend Score"] = _min_max(df["Dividend Yield %"])
    df["P/E Score"] = _min_max(pe, higher_is_better=False)
    return df


def pharmapulse_score(metrics_df, weights=None):
    """Score every company in metrics_df (which should be the full universe).

    Returns all rows sorted best first, with NaN "PharmaPulse Score" for
    companies missing any component (sorted last).
    """
    weights = config.SCORE_WEIGHTS if weights is None else weights
    if not math.isclose(sum(weights.values()), 1.0):
        raise ValueError(f"score weights must sum to 1.0, got {sum(weights.values())}")

    df = component_scores(metrics_df)
    # Plain Series addition propagates NaN: any missing component -> NaN score.
    df["PharmaPulse Score"] = sum(df[col] * w for col, w in weights.items())
    return df.sort_values("PharmaPulse Score", ascending=False, na_position="last")
