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

def calculate_pharmapulse_score(df):
    score_df = df.copy()

    score_df["Return Score"] = (
        score_df["Return %"] / score_df["Return %"].max()
    ) * 100

    score_df["Risk Score Norm"] = (
        score_df["Risk Score"] / score_df["Risk Score"].max()
    ) * 100

    max_dividend = max(score_df["Dividend Yield %"].max(), 0.01)

    score_df["Dividend Score"] = (
        score_df["Dividend Yield %"] / max_dividend
    ) * 100

    pe_max = score_df["P/E Ratio"].max()

    if pe_max > 0:
        score_df["PE Score"] = (
            1 - score_df["P/E Ratio"] / pe_max
        ) * 100
    else:
        score_df["PE Score"] = 0

    score_df["PharmaPulse Score"] = (
        score_df["Return Score"] * 0.40 +
        score_df["Risk Score Norm"] * 0.30 +
        score_df["Dividend Score"] * 0.15 +
        score_df["PE Score"] * 0.15
    )

    return score_df.sort_values(
        "PharmaPulse Score",
        ascending=False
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

rows = []
chart_data = pd.DataFrame()

for company in selected:
    ticker = companies[company]
    try:
        metrics = get_company_metrics(ticker)
    except Exception as exc:
        st.warning(f"Could not load data for {company} ({ticker}): {exc}")
        continue

    rows.append({
        "Company": company,
        "Return %": round(metrics["return"], 2),
        "Volatility %": round(metrics["volatility"], 2),
        "Risk Score": round(metrics["risk_score"], 2),
        "Dividend Yield %": round(metrics["dividend"], 2),
        "P/E Ratio": round(metrics["pe"], 2)
    })

    history = metrics["history"]
    normalized = history / history.iloc[0] * 100
    chart_data[company] = normalized

df = pd.DataFrame(rows)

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
st.dataframe(df, use_container_width=True)

# --------------------------------------------------
# PERFORMANCE CHART
# --------------------------------------------------

st.subheader("1-Year relative performance")
st.line_chart(chart_data)

# --------------------------------------------------
# PHARMAPULSE RANKINGS
# --------------------------------------------------

if not df.empty:
    ranked = calculate_pharmapulse_score(df)
    unscored = ranked.loc[ranked["PharmaPulse Score"].isna(), "Company"].tolist()
    ranked = ranked.dropna(subset=["PharmaPulse Score"])

    st.subheader("PharmaPulse rankings")

    if unscored:
        st.caption(f"Not ranked (missing data): {', '.join(unscored)}")

    st.dataframe(
        ranked[["Company", "PharmaPulse Score"]],
        use_container_width=True
    )

    if not ranked.empty:
        winner = ranked.iloc[0]

        st.success(
            f"Top-ranked company: **{winner['Company']}** "
            f"with a PharmaPulse Score of **{winner['PharmaPulse Score']:.1f}**"
        )

# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.caption(
    "PharmaPulse v1.0 | Live financial data powered by yfinance"
)