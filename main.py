import math

import yfinance as yf
import matplotlib.pyplot as plt
import time

companies = {
    "AZN": "AstraZeneca",
    "LLY": "Eli Lilly",
    "RHHBY": "Roche",
    "SNY": "Sanofi",
    "GSK": "GSK"
}

returns = {}
volatility = {}
risk_score = {}
market_caps = {}
dividend_yields = {}
pe_ratios = {}

def get_market_cap(stock):
    # fast_info is quicker and less prone to silently returning None
    try:
        cap = stock.fast_info.get("marketCap")
        if cap:
            return cap
    except Exception:
        pass

    # fallback: derive it manually from shares outstanding * last price
    try:
        info = stock.info
        cap = info.get("marketCap")
        if cap:
            return cap
        shares = info.get("sharesOutstanding")
        last_price = stock.fast_info.get("lastPrice")
        if shares and last_price:
            return shares * last_price
    except Exception:
        pass

    return math.nan

def get_info_field(stock, field, default=math.nan):
    """Fetch a single field from .info with basic retry on transient failures."""
    for attempt in range(3):
        try:
            info = stock.info
            value = info.get(field)
            try:
                value = float(value)
            except (TypeError, ValueError):
                return default
            return value if math.isfinite(value) else default
        except Exception:
            time.sleep(1.5 * (attempt + 1))
    return default

plt.figure(figsize=(14, 8))

for ticker, company in companies.items():

    stock = yf.Ticker(ticker)

    market_caps[company] = get_market_cap(stock)
    # yfinance >= 0.2.54 returns dividendYield already in percent (1.72 = 1.72%)
    dividend_yields[company] = get_info_field(stock, "dividendYield")
    pe_ratios[company] = get_info_field(stock, "trailingPE")

    # missing price history -> NaN price metrics, but keep the run going
    try:
        history = stock.history(period="1y")
    except Exception as exc:
        print(f"Warning: could not fetch price history for {ticker}: {exc}")
        history = None

    if history is None or history.empty or len(history["Close"].dropna()) < 2:
        print(f"Warning: no usable price history for {ticker} ({company}); "
              "excluding it from return/volatility rankings")
        returns[company] = math.nan
        volatility[company] = math.nan
        risk_score[company] = math.nan
        time.sleep(1)
        continue

    close = history["Close"].dropna()

    # calculate yearly return
    start_price = close.iloc[0]
    end_price = close.iloc[-1]

    yearly_return = ((end_price - start_price) / start_price) * 100

    returns[company] = yearly_return
    daily_returns = close.pct_change()

    annual_volatility = daily_returns.std() * (252 ** 0.5) * 100

    volatility[company] = annual_volatility

    if annual_volatility and not math.isnan(annual_volatility):
        risk_score[company] = yearly_return / annual_volatility
    else:
        risk_score[company] = math.nan

    # create normalized graph
    normalized = close / start_price * 100

    plt.plot(
        normalized.index,
        normalized,
        label=company
    )

    time.sleep(1)  # small delay avoids throttling

# graph
plt.title("PharmaPulse: 1-Year Relative Performance")
plt.xlabel("Date")
plt.ylabel("Indexed Return (Start = 100)")
plt.legend(loc="upper left")
plt.grid(True)

plt.savefig("pharmapulse_comparison.png")
plt.show()


def is_missing(value):
    return value is None or (isinstance(value, float) and math.isnan(value))


def rank(data, reverse):
    """Sort (company, value) pairs, dropping missing values instead of treating them as 0."""
    present = [(c, v) for c, v in data.items() if not is_missing(v)]
    missing = [c for c, v in data.items() if is_missing(v)]
    return sorted(present, key=lambda x: x[1], reverse=reverse), missing


def print_missing(missing):
    if missing:
        print(f"   (no data, excluded: {', '.join(missing)})")


def format_market_cap(value):
    if value >= 1_000_000_000_000:
        return f"${value / 1_000_000_000_000:.2f}T"
    elif value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.0f}B"
    else:
        return f"${value:,.0f}"
    


# ranking section
print("\n")
print("=" * 40)
print("      PHARMAPULSE RANKINGS")
print("=" * 40)

ranking, missing = rank(returns, reverse=True)

for i, (company, ret) in enumerate(ranking, 1):
    print(f"{i}. {company:<15} {ret:.2f}%")
print_missing(missing)

if ranking:
    winner = ranking[0]
    print("\n🏆 Winner:")
    print(f"{winner[0]} ({winner[1]:.2f}%)")
print("\n")
print("=" * 40)
print("      VOLATILITY RANKINGS")
print("=" * 40)

vol_rank, missing = rank(volatility, reverse=False)

for i, (company, vol) in enumerate(vol_rank, 1):
    print(f"{i}. {company:<15} {vol:.2f}%")
print_missing(missing)

print("\n")
print("=" * 40)
print("      RISK-ADJUSTED RANKINGS")
print("=" * 40)

risk_rank, missing = rank(risk_score, reverse=True)

for i, (company, score) in enumerate(risk_rank, 1):
    print(f"{i}. {company:<15} {score:.2f}")
print_missing(missing)

if risk_rank:
    print("\n🏆 Best Risk-Adjusted Investment:")
    print(f"{risk_rank[0][0]} ({risk_rank[0][1]:.2f})")

print("\n")
print("=" * 40)
print("      MARKET CAP RANKINGS")
print("=" * 40)

market_rank, missing = rank(market_caps, reverse=True)

for i, (company, cap) in enumerate(market_rank, 1):
    print(f"{i}. {company:<15} {format_market_cap(cap)}")
print_missing(missing)

print("\n")
print("=" * 40)
print("      DIVIDEND YIELD RANKINGS")
print("=" * 40)

div_rank, missing = rank(dividend_yields, reverse=True)

for i, (company, yld) in enumerate(div_rank, 1):
    print(f"{i}. {company:<15} {yld:.2f}%")
print_missing(missing)
print("\n")
print("=" * 40)

print("\n")
print("=" * 40)
print("      P/E RATIO RANKINGS")
print("=" * 40)

pe_rank, missing = rank(pe_ratios, reverse=False)

for i, (company, pe) in enumerate(pe_rank, 1):
    print(f"{i}. {company:<15} {pe:.2f}")
print_missing(missing)