"""Shared Streamlit pieces for the dashboard pages (market data loader, price chart).

Defined in one module so every page uses the same cached fetch.
"""

import altair as alt
import streamlit as st

import data
import metrics

# --------------------------------------------------
# MARKET DATA
# --------------------------------------------------

@st.cache_data(ttl=3600, show_spinner="Fetching market data...")
def load_universe():
    """Fetch and compute everything for the full universe.

    Cached for an hour: Streamlit reruns the whole script on every widget
    change, and without this it would re-download all tickers each time.
    """
    universe = data.fetch_universe()
    errors = [
        f"{c.name} ({c.ticker}): {e}" for c in universe for e in c.errors
    ]
    return (
        metrics.metrics_table(universe),
        data.normalize(data.aligned_prices(universe)),
        errors,
    )


def performance_chart(normalized):
    """Line chart of indexed prices with a y-axis fitted to the data
    (st.line_chart always starts at 0, which flattens the lines)."""
    long = (
        normalized.rename_axis("Date")
        .reset_index()
        .melt("Date", var_name="Company", value_name="Indexed (start = 100)")
    )
    return (
        alt.Chart(long)
        .mark_line()
        .encode(
            x=alt.X("Date:T", title=None),
            y=alt.Y("Indexed (start = 100):Q", scale=alt.Scale(zero=False)),
            color=alt.Color("Company:N", legend=alt.Legend(orient="bottom")),
            tooltip=[
                alt.Tooltip("Date:T"),
                "Company:N",
                alt.Tooltip("Indexed (start = 100):Q", format=".1f"),
            ],
        )
        .interactive(bind_y=False)
    )
