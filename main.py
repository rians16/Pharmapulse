"""PharmaPulse CLI: print metric rankings and save a relative-performance chart."""

import matplotlib.pyplot as plt

import config
import data
import metrics

CHART_PATH = "pharmapulse_comparison.png"


def format_market_cap(value):
    if value >= 1_000_000_000_000:
        return f"${value / 1_000_000_000_000:.2f}T"
    elif value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.0f}B"
    else:
        return f"${value:,.0f}"


def print_ranking(table, column, title, higher_is_better, fmt, winner_label=None,
                  detail=None):
    """Print one ranking. Companies with no value are excluded and listed,
    never ranked as if the value were 0."""
    print("\n")
    print("=" * 40)
    print(f"      {title}")
    print("=" * 40)

    values = table.set_index("Company")[column]
    ranked = values.dropna().sort_values(ascending=not higher_is_better)
    missing = values[values.isna()].index.tolist()

    for i, (company, value) in enumerate(ranked.items(), 1):
        extra = f"  {detail(company)}" if detail else ""
        print(f"{i}. {company:<15} {fmt(value):>8}{extra}")
    if missing:
        print(f"   (no data, excluded: {', '.join(missing)})")

    if winner_label and not ranked.empty:
        print(f"\n🏆 {winner_label}:")
        print(f"{ranked.index[0]} ({fmt(ranked.iloc[0])})")


def plot_relative_performance(universe):
    normalized = data.normalize(data.aligned_prices(universe))
    if normalized.empty:
        print("Warning: no price history available; skipping chart")
        return

    plt.figure(figsize=(14, 8))
    for company in normalized.columns:
        plt.plot(normalized.index, normalized[company], label=company)

    plt.title(f"PharmaPulse: {config.LOOKBACK_LABEL} Relative Performance")
    plt.xlabel("Date")
    plt.ylabel("Indexed Total Return, dividends included (Start = 100)")
    plt.legend(loc="upper left")
    plt.grid(True)
    plt.savefig(CHART_PATH)
    plt.show()


def main():
    universe = data.fetch_universe()
    for company in universe:
        for error in company.errors:
            print(f"Warning: {company.ticker} ({company.name}): {error}")

    plot_relative_performance(universe)
    table = metrics.metrics_table(universe)

    pct = lambda v: f"{v:.2f}%"
    num = lambda v: f"{v:.2f}"

    by_company = table.set_index("Company")

    def return_split(company):
        row = by_company.loc[company]
        return (f"(price {row['Price Return %']:.2f}% "
                f"+ dividends {row['Dividend Return %']:.2f}%)")

    print_ranking(table, "Total Return %", "TOTAL RETURN RANKINGS", True, pct,
                  "Winner", detail=return_split)
    print_ranking(table, "Volatility %", "VOLATILITY RANKINGS", False, pct)
    print_ranking(table, "Risk Score", "RISK-ADJUSTED RANKINGS", True, num,
                  "Best Risk-Adjusted Investment")
    print_ranking(table, "Market Cap", "MARKET CAP RANKINGS", True, format_market_cap)
    print_ranking(table, "Dividend Yield %", "DIVIDEND YIELD RANKINGS", True, pct)
    print_ranking(table, "P/E Ratio", "P/E RATIO RANKINGS", False, num)


if __name__ == "__main__":
    main()
