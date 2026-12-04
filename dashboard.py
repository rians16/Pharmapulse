import math

import streamlit as st
import yfinance as yf
import pandas as pd

# --------------------------------------------------
# PAGE CONFIG
# --------------------------------------------------

st.set_page_config(
    page_title="PharmaPulse",
    page_icon="💊",
    layout="wide"
)

# --------------------------------------------------
# COMPANY LIST
# --------------------------------------------------

companies = {
    "AstraZeneca": "AZN",
    "Eli Lilly": "LLY",
    "Roche": "RHHBY",
    "Sanofi": "SNY",
    "GSK": "GSK"
}

# --------------------------------------------------
# DATA COLLECTION
# --------------------------------------------------

def _number_or_nan(value):
    """Missing or non-numeric fields become NaN, never 0."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return math.nan
    return value if math.isfinite(value) else math.nan


def get_company_metrics(ticker):
    """Fetch metrics for one ticker. Any missing piece becomes NaN; raises only
    if there is no usable price history at all."""
    stock = yf.Ticker(ticker)
    history = stock.history(period="1y")
    close = history["Close"].dropna() if "Close" in history else history

    if len(close) < 2:
        raise ValueError(f"no usable price history returned for {ticker}")

    try:
        info = stock.info or {}
    except Exception:
        info = {}

    start = close.iloc[0]
    end = close.iloc[-1]

    yearly_return = ((end - start) / start) * 100

    daily_returns = close.pct_change()
    volatility = daily_returns.std() * (252 ** 0.5) * 100

    if volatility and math.isfinite(volatility):
        risk_score = yearly_return / volatility
    else:
        risk_score = math.nan

    # yfinance >= 0.2.54 returns dividendYield already in percent (e.g. 1.72 = 1.72%);
    # verified against dividendRate / previousClose. Do not multiply by 100.
    dividend = _number_or_nan(info.get("dividendYield"))

    pe = _number_or_nan(info.get("trailingPE"))

    return {
        "return": yearly_return,
        "volatility": volatility,
        "risk_score": risk_score,
        "dividend": dividend,
        "pe": pe,
        "history": close
    }

# --------------------------------------------------
# PHARMAPULSE SCORE
# --------------------------------------------------
#
# A transparent, backward-looking heuristic over trailing 1-year data.
# It is NOT a forecast and says nothing about future returns.
#
# Each component is min-max scaled to 0-100 across the FULL company
# universe (not just the user's selection), so a company's score does not
# depend on what else is selected. Min-max handles negative values: the
# best company on a component gets 100, the worst 0, linear in between.
#
# Return is counted once. The old "Risk Score" component (return /
# volatility) re-used return on top of a separate Return Score, so return
# was effectively double-weighted. The risk component is now volatility
# alone (lower is better), keeping return and risk as independent inputs.
#
# Companies missing any component are not scored, rather than having the
# gap treated as 0.

# Weights must sum to 1.0. Keys are the component column names.
SCORE_WEIGHTS = {
    "Return Score": 0.40,          # trailing 1y price return, higher is better
    "Low Volatility Score": 0.30,  # annualised volatility, lower is better
    "Dividend Score": 0.15,        # dividend yield, higher is better
    "P/E Score": 0.15,             # trailing P/E, lower is better
}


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


def calculate_pharmapulse_score(universe_df):
    """Score every company in universe_df; returns all rows, best first,
    with NaN PharmaPulse Score for companies missing any component."""
    assert math.isclose(sum(SCORE_WEIGHTS.values()), 1.0), "weights must sum to 1"

    score_df = universe_df.copy()

    # P/E is not meaningful for non-positive earnings; treat as missing
    # instead of letting it rank as the "cheapest" stock.
    pe = score_df["P/E Ratio"].where(score_df["P/E Ratio"] > 0)

    score_df["Return Score"] = _min_max(score_df["Return %"])
    score_df["Low Volatility Score"] = _min_max(
        score_df["Volatility %"], higher_is_better=False
    )
    score_df["Dividend Score"] = _min_max(score_df["Dividend Yield %"])
    score_df["P/E Score"] = _min_max(pe, higher_is_better=False)

    # sum with skipna=False: any missing component -> NaN composite
    score_df["PharmaPulse Score"] = sum(
        score_df[col] * weight for col, weight in SCORE_WEIGHTS.items()
    )

    return score_df.sort_values(
        "PharmaPulse Score",
        ascending=False,
        na_position="last"
    )

# --------------------------------------------------
# DASHBOARD HEADER
# --------------------------------------------------

st.title("PharmaPulse")
st.subheader("Pharmaceutical market intelligence dashboard")

selected = st.multiselect(
    "Compare companies",
    list(companies.keys()),
    default=["AstraZeneca", "Eli Lilly", "GSK"]
)

# --------------------------------------------------
# ANALYTICS
# --------------------------------------------------

# Fetch the whole universe so scores are comparable regardless of selection.
rows = []
histories = {}

for company, ticker in companies.items():
    try:
        metrics = get_company_metrics(ticker)
    except Exception as exc:
        st.warning(f"Could not load data for {company} ({ticker}): {exc}")
        continue

    rows.append({
        "Company": company,
        "Return %": metrics["return"],
        "Volatility %": metrics["volatility"],
        "Risk Score": metrics["risk_score"],
        "Dividend Yield %": metrics["dividend"],
        "P/E Ratio": metrics["pe"]
    })
    histories[company] = metrics["history"]

universe_df = pd.DataFrame(
    rows,
    columns=["Company", "Return %", "Volatility %", "Risk Score",
             "Dividend Yield %", "P/E Ratio"]
)
df = universe_df[universe_df["Company"].isin(selected)].reset_index(drop=True)

chart_data = pd.DataFrame()
for company in df["Company"]:
    history = histories[company]
    chart_data[company] = history / history.iloc[0] * 100

# --------------------------------------------------
# METRIC CARDS
# --------------------------------------------------

if selected and df.empty:
    st.error("No data could be loaded for the selected companies. Try again later.")

if not df.empty:
    col1, col2, col3 = st.columns(3)

    if df["Return %"].notna().any():
        best_return = df.loc[df["Return %"].idxmax()]
        col1.metric(
            "Best Return",
            best_return["Company"],
            f"{best_return['Return %']:.2f}%"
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
st.dataframe(df.round(2), use_container_width=True)

# --------------------------------------------------
# PERFORMANCE CHART
# --------------------------------------------------

st.subheader("1-Year relative performance")
st.line_chart(chart_data)

# --------------------------------------------------
# PHARMAPULSE RANKINGS
# --------------------------------------------------

if not df.empty:
    scored = calculate_pharmapulse_score(universe_df)
    scored = scored[scored["Company"].isin(selected)]
    unscored = scored.loc[scored["PharmaPulse Score"].isna(), "Company"].tolist()
    ranked = scored.dropna(subset=["PharmaPulse Score"])

    st.subheader("PharmaPulse rankings")
    st.caption(
        "A backward-looking heuristic over trailing 1-year data, not a forecast "
        "or investment advice. Each component is scaled 0-100 across all "
        f"{len(companies)} tracked companies (best = 100, worst = 0); weights: "
        + ", ".join(f"{k} {v:.0%}" for k, v in SCORE_WEIGHTS.items()) + "."
    )

    if unscored:
        st.caption(f"Not ranked (missing data): {', '.join(unscored)}")

    st.dataframe(
        ranked[["Company", *SCORE_WEIGHTS, "PharmaPulse Score"]].round(1),
        use_container_width=True,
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