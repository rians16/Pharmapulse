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

def get_company_metrics(ticker):
    stock = yf.Ticker(ticker)
    history = stock.history(period="1y")
    info = stock.info

    start = history["Close"].iloc[0]
    end = history["Close"].iloc[-1]

    yearly_return = ((end - start) / start) * 100

    daily_returns = history["Close"].pct_change()
    volatility = daily_returns.std() * (252 ** 0.5) * 100

    risk_score = yearly_return / volatility if volatility != 0 else 0

    dividend = info.get("dividendYield", 0)
    if dividend is None:
        dividend = 0
    dividend *= 100

    pe = info.get("trailingPE", 0)
    if pe is None:
        pe = 0

    return {
        "return": yearly_return,
        "volatility": volatility,
        "risk_score": risk_score,
        "dividend": dividend,
        "pe": pe,
        "history": history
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
    metrics = get_company_metrics(companies[company])

    rows.append({
        "Company": company,
        "Return %": round(metrics["return"], 2),
        "Volatility %": round(metrics["volatility"], 2),
        "Risk Score": round(metrics["risk_score"], 2),
        "Dividend Yield %": round(metrics["dividend"], 2),
        "P/E Ratio": round(metrics["pe"], 2)
    })

    history = metrics["history"]
    normalized = history["Close"] / history["Close"].iloc[0] * 100
    chart_data[company] = normalized

df = pd.DataFrame(rows)

# --------------------------------------------------
# METRIC CARDS
# --------------------------------------------------

if not df.empty:
    best_return = df.loc[df["Return %"].idxmax()]
    best_risk = df.loc[df["Risk Score"].idxmax()]
    avg_volatility = df["Volatility %"].mean()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Best Return",
        best_return["Company"],
        f"{best_return['Return %']:.2f}%"
    )

    col2.metric(
        "Best Risk-Adjusted",
        best_risk["Company"],
        f"{best_risk['Risk Score']:.2f}"
    )

    col3.metric(
        "Average Volatility",
        f"{avg_volatility:.2f}%"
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

    st.subheader("PharmaPulse rankings")

    st.dataframe(
        ranked[["Company", "PharmaPulse Score"]],
        use_container_width=True
    )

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