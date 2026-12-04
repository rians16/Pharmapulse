"""PharmaPulse Streamlit dashboard. Run with: streamlit run dashboard.py"""

import altair as alt
import pandas as pd
import streamlit as st

import config
import data
import metrics
import scoring

# --------------------------------------------------
# PAGE CONFIG
# --------------------------------------------------

st.set_page_config(
    page_title="PharmaPulse",
    page_icon="💊",
    layout="wide"
)

DEFAULT_SELECTION = ["AstraZeneca", "Eli Lilly", "GSK"]
TABLE_COLUMNS = ["Company", "Price Return %", "Dividend Return %", "Total Return %",
                 "Volatility %", "Risk Score",
                 "Dividend Yield %", "P/E Ratio"]

# --------------------------------------------------
# DATA COLLECTION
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

# --------------------------------------------------
# DASHBOARD HEADER
# --------------------------------------------------

st.title("PharmaPulse")
st.subheader("Pharmaceutical market intelligence dashboard")

selected = st.multiselect(
    "Compare companies",
    list(config.COMPANIES.values()),
    default=DEFAULT_SELECTION
)

if st.button("Refresh data", help="Data is cached for an hour. Click to re-fetch from Yahoo Finance now."):
    load_universe.clear()

universe_df, normalized_prices, fetch_errors = load_universe()

for error in fetch_errors:
    st.warning(f"Data problem for {error}")

loaded = universe_df.dropna(subset=["Total Return %"])
df = loaded[loaded["Company"].isin(selected)].reset_index(drop=True)

# --------------------------------------------------
# METRIC CARDS
# --------------------------------------------------

if selected and df.empty:
    st.error("No data could be loaded for the selected companies. Try again later.")

if not df.empty:
    col1, col2, col3 = st.columns(3)

    if df["Total Return %"].notna().any():
        best_return = df.loc[df["Total Return %"].idxmax()]
        col1.metric(
            "Best Total Return",
            best_return["Company"],
            f"{best_return['Total Return %']:.2f}%",
            help="Price return plus dividends over the period"
        )

    if df["Risk Score"].notna().any():
        best_risk = df.loc[df["Risk Score"].idxmax()]
        col2.metric(
            "Best Risk-Adjusted",
            best_risk["Company"],
            f"{best_risk['Risk Score']:.2f}"
        )

    if df["Volatility %"].notna().any():
        col3.metric(
            "Average Volatility",
            f"{df['Volatility %'].mean():.2f}%"
        )

# --------------------------------------------------
# COMPARISON TABLE
# --------------------------------------------------

st.subheader("Company comparison")
st.caption(
    "Total return = price return + dividend return (dividend-adjusted closes). "
    "Risk Score = total return / volatility."
)
st.dataframe(df[TABLE_COLUMNS].round(2), width="stretch", hide_index=True)

# --------------------------------------------------
# PERFORMANCE CHART
# --------------------------------------------------

st.subheader(f"{config.LOOKBACK_LABEL} relative performance")
chart_cols = [c for c in df["Company"] if c in normalized_prices.columns]
if chart_cols:
    st.caption("Total return (price plus dividends), indexed to 100 at the start of the period.")
    st.altair_chart(performance_chart(normalized_prices[chart_cols]), width="stretch")

# --------------------------------------------------
# PHARMAPULSE RANKINGS
# --------------------------------------------------

if not df.empty:
    # Score the whole universe, then show the selection, so a company's score
    # does not depend on what else is selected.
    scored = scoring.pharmapulse_score(universe_df)
    scored = scored[scored["Company"].isin(df["Company"])]
    unscored = scored.loc[scored["PharmaPulse Score"].isna(), "Company"].tolist()
    ranked = scored.dropna(subset=["PharmaPulse Score"])

    st.subheader("PharmaPulse rankings")
    st.caption(
        f"A backward-looking heuristic over trailing {config.LOOKBACK_LABEL.lower()} "
        "data, not a forecast or investment advice. Each component is scaled "
        f"0-100 across all {len(config.COMPANIES)} tracked companies "
        "(best = 100, worst = 0); weights: "
        + ", ".join(f"{k} {v:.0%}" for k, v in config.SCORE_WEIGHTS.items()) + "."
    )

    if unscored:
        st.caption(f"Not ranked (missing data): {', '.join(unscored)}")

    st.dataframe(
        ranked[["Company", *config.SCORE_WEIGHTS, "PharmaPulse Score"]].round(1),
        width="stretch",
        hide_index=True
    )

    if not ranked.empty:
        winner = ranked.iloc[0]

        st.success(
            f"Highest PharmaPulse Score among selected: **{winner['Company']}** "
            f"({winner['PharmaPulse Score']:.1f})"
        )

# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.caption(
    "PharmaPulse v1.0 | Live financial data powered by yfinance"
)
