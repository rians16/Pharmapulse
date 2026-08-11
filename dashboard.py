import streamlit as st
import yfinance as yf
import pandas as pd

st.set_page_config(
    page_title="PharmaPulse",
    page_icon="💊",
    layout="wide"
)

companies = {
    "AstraZeneca": "AZN",
    "Eli Lilly": "LLY",
    "Roche": "RHHBY",
    "Sanofi": "SNY",
    "GSK": "GSK"
}

def get_company_metrics(ticker):
    stock = yf.Ticker(ticker)
    history = stock.history(period="1y")

    start = history["Close"].iloc[0]
    end = history["Close"].iloc[-1]

    yearly_return = ((end - start) / start) * 100

    daily_returns = history["Close"].pct_change()
    volatility = daily_returns.std() * (252 ** 0.5) * 100

    risk_score = yearly_return / volatility

    return {
        "return": yearly_return,
        "volatility": volatility,
        "risk_score": risk_score,
        "history": history
    }

st.title("PharmaPulse")
st.subheader("Pharmaceutical market intelligence dashboard")

selected = st.multiselect(
    "Compare companies",
    list(companies.keys()),
    default=["AstraZeneca", "Eli Lilly", "GSK"]
)

rows = []
chart_data = pd.DataFrame()

for company in selected:
    metrics = get_company_metrics(companies[company])

    rows.append({
        "Company": company,
        "Return %": round(metrics["return"], 2),
        "Volatility %": round(metrics["volatility"], 2),
        "Risk Score": round(metrics["risk_score"], 2)
    })

    history = metrics["history"]
    normalized = history["Close"] / history["Close"].iloc[0] * 100
    chart_data[company] = normalized

df = pd.DataFrame(rows)

st.dataframe(df, use_container_width=True)

st.subheader("1-Year Relative Performance")
st.line_chart(chart_data)

if len(df) > 0:
    best = df.loc[df["Risk Score"].idxmax()]

    st.success(
        f"Best risk-adjusted investment: **{best['Company']}** "
        f"(Score: {best['Risk Score']:.2f})"
    )