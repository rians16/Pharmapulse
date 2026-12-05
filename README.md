# PharmaPulse

PharmaPulse pulls one year of market data for five large pharmaceutical
companies from Yahoo Finance (via [yfinance](https://github.com/ranaroussi/yfinance)),
computes a handful of standard metrics, and ranks the companies on each one.
It also combines four of them into a composite **PharmaPulse Score**.

| Ticker | Company     | US listing                    |
|--------|-------------|-------------------------------|
| AZN    | AstraZeneca | NYSE                          |
| LLY    | Eli Lilly   | NYSE                          |
| RHHBY  | Roche       | OTCQX (American Depositary Receipt) |
| SNY    | Sanofi      | Nasdaq                        |
| GSK    | GSK         | NYSE                          |

The ticker list, lookback period and score weights are in `config.py`.

> **Not investment advice.** Every number here describes the *past* year. Nothing
> in this project forecasts future performance.

## Setup

Requires Python 3.11+ (pandas 3 needs it).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running

### Command line: `main.py`

```bash
python main.py
```

Prints rankings for total return (each split into price and dividend parts),
volatility, risk-adjusted return, market cap, dividend yield and P/E. It also saves a chart of each stock's total return
(price plus dividends) indexed to 100 at the start of the period, as `pharmapulse_comparison.png`, and opens it
in a window. The CLI does not print the composite score.

### Dashboard: `dashboard.py`

```bash
streamlit run dashboard.py
```

Opens an interactive dashboard in your browser. Pick which companies to compare
to see metric cards, a comparison table, an interactive performance chart and
the PharmaPulse Score rankings. Data is cached for an hour. **Refresh data**
re-fetches it straight away, for example after a Yahoo rate limit.

## Clinical pipeline data (in progress)

A second layer pairs each company with its clinical pipeline from the
[ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/api) (no key needed).
Run from the repository root:

```bash
python -m pipeline.discover_sponsors "Eli Lilly"   # list sponsor-name strings + trial counts
python -m pipeline.fetch                           # fetch/cache trials for curation/sponsors.json
python -m pipeline.fetch --refresh                 # ignore the cache and re-fetch
python -m pipeline.assets                          # trials -> assets + review queue
python -m pipeline.conditions                      # condition strings -> therapeutic areas
python -m pipeline.weighting                       # risk-weighted pipeline per company
```

- `curation/sponsors.json`: hand-curated map of parent company → exact
  sponsor-name strings (subsidiaries, acquired companies, historical names).
- `output/assets.json` and `output/asset_areas.json` are committed so the
  dashboard's Pipeline page works without the trial cache; rerun
  `pipeline.assets` and `pipeline.conditions` and commit them to update.
- `cache/trials/`: raw API responses, unmodified, keyed by company,
  sponsor string and fetch date (git-ignored; about 250 MB for five companies).
- `python -m pipeline.assets` groups trials into assets (one asset = one drug)
  and writes `output/assets.json` / `.csv` plus the review queue
  `curation/unmatched_drugs.csv`. A drug counts as a company's asset only
  with ownership evidence: its code prefix (`code_prefixes` in
  `sponsors.json`), an alias (`curation/drug_aliases.json`) or your
  approval (`curation/owned_drugs.json`). Combination names are never
  split automatically; mixed-phase trials count at the lower phase.
  Study-design labels ("Formulation A", "Part B", "cohort 3") are stripped from
  names, and a bare compound code is merged with another name when a trial
  record says they are the same drug; every merge is listed in
  `curation/auto_merges.csv` and can be vetoed with `do_not_merge` in
  `drug_aliases.json`.
- `python -m pipeline.conditions` maps the condition strings found in the
  cache to therapeutic areas (`curation/conditions.json`, most frequent
  first) using keyword rules in `pipeline/conditions.py`. Cancer terms win
  over organ terms, then infection terms. Boundary diseases are settled by
  the review decisions in `DECISIONS` (e.g. diabetes and obesity are
  Metabolic, asthma Respiratory, transplantation its own Transplant area).
  Remaining boundary diseases and anything no rule matches are left
  unmapped and listed in
  `curation/unmapped_conditions.csv`. Entries you edit with a basis other
  than `rule: ...` survive regeneration. The Vaccines area cannot be read
  from condition text. Dental and oral-care conditions are left unmapped.
- The same command gives each counted asset one area, the area of its
  most advanced trial (most trials at the highest phase; ties broken by
  trials across all phases; remaining ties get no area), written to
  `output/asset_areas.json`.
- `python -m pipeline.weighting` risk-weights each company's pipeline with
  the likelihood of approval (LOA) per (area, phase) that you enter in
  `curation/phase_success.json` (each with a `source`). Nothing is
  pre-filled and there is no default: an asset whose cell is empty is
  reported as unweighted and left out of the totals. Pipeline = counted
  assets with an ongoing trial led by the company ("active, not recruiting"
  trials started over 5 years ago don't count), Phase 1-3 (Phase 4 counts as marketed and
  is reported separately). Output: risk-weighted asset count by phase and
  by area, and per USD billion of market cap (from the yfinance price
  layer), in `output/pipeline_weighted.json` and `output/pipeline_assets.csv`.
  This is a comparison to market cap only, not a valuation.
- The dashboard's **Pipeline** page (sidebar, `pages/1_Pipeline.py`) shows
  the cross-company ranking of risk-weighted pipeline per $bn of market
  cap and a profile per company: pipeline by phase and by area with the
  LOA values and asset counts behind each figure, every exclusion with
  its count, the share-price chart and the asset list. It recomputes on
  load, so edits to `phase_success.json` show up on refresh.
- `reports/stage7_gsk_comparison.md` checks the tool's GSK output against
  GSK's own Q3 2026 pipeline list and explains every difference.
- Scope: interventional trials with at least one site in the countries in
  `config.CTGOV_LOCATION_COUNTRIES` (US, Canada, Mexico), where a curated
  sponsor string is the lead sponsor or a collaborator. Each trial records
  which role the company had.

## Project layout

| File           | Purpose |
|----------------|---------|
| `config.py`    | Ticker list, lookback period, score weights, fetch settings |
| `data.py`      | Fetching from yfinance, cleaning, aligning price series on a common date index |
| `metrics.py`   | Return, volatility and risk-adjusted return; missing data gives NaN |
| `scoring.py`   | The PharmaPulse Score |
| `main.py`      | CLI front end |
| `dashboard.py` | Streamlit front end (market page) |
| `pages/1_Pipeline.py` | Streamlit pipeline page |
| `ui.py`        | Shared Streamlit loader and chart |

## Metrics

All metrics use the trailing `LOOKBACK_PERIOD` (default 1 year) of daily data.

| Metric | Definition |
|--------|------------|
| **Price Return %** | `(last close − first close) / first close × 100` on *unadjusted* closes: price movement only. |
| **Total Return %** | The same calculation on dividend- and split-adjusted closes (Yahoo's "Adj Close"): price plus dividends. |
| **Dividend Return %** | Total Return % − Price Return %: the part of the period's return that came from dividends. |
| **Volatility %** | Standard deviation of daily returns on adjusted closes × √252 × 100 (annualised). Adjusted closes keep ex-dividend price drops from counting as losses. |
| **Risk Score** | Total Return % ÷ Volatility %: return per unit of volatility. It's like a Sharpe ratio, but with no risk-free rate subtracted. |
| **Market cap** | From yfinance `fast_info`, falling back to `info["marketCap"]`, then shares outstanding × last price. |
| **Dividend Yield %** | Yahoo's `dividendYield`. In yfinance ≥ 0.2.54 this is already a percentage (1.72 means 1.72%). |
| **P/E Ratio** | Yahoo's `trailingPE`. |

**Missing data is never treated as zero.** If Yahoo returns nothing for a field,
the value is NaN and that company is left out of that ranking, with a note
listing who was excluded. Without this, a company with no P/E would rank as the
cheapest stock. If one ticker fails to fetch, the run continues without it.

## PharmaPulse Score

The score is a transparent, **backward-looking heuristic** over the trailing
year's data. It summarises how the companies compare on four measures over the
past year. It isn't a forecast, a valuation model or a buy/sell signal.

### Method

1. Each component is min-max scaled to 0–100 across **all five companies**.
   The best company on that component gets 100, the worst gets 0, and the rest
   fall linearly in between:

   | Component | Input | Better is | Weight |
   |-----------|-------|-----------|--------|
   | Price Return Score | Price Return % | higher | 40% |
   | Low Volatility Score | Volatility % | lower | 30% |
   | Dividend Score | Dividend Yield % | higher | 15% |
   | P/E Score | P/E Ratio | lower | 15% |

2. The score is the weighted sum of the four component scores (range 0–100).
   The weights are in `config.SCORE_WEIGHTS` and must sum to 1.

Design choices:

- **Scored across all five companies, not just the selection.** A company's
  score doesn't change depending on which others are selected in the dashboard.
- **Min-max rather than dividing by the maximum.** Dividing by the maximum
  breaks with negative numbers: a negative top return flips the ranking, and a
  negative P/E could score above 100. Min-max handles both.
- **Return is counted once.** An earlier version also included return ÷
  volatility as a "risk" component, which counted return twice. The risk
  component is now volatility alone.
- **Dividends are counted once.** The return component uses *price* return, so
  dividends affect the score only through the Dividend Score. Using total
  return there would reward dividends twice.
- **Missing data means no score.** A company missing any component isn't
  ranked. A zero or negative P/E counts as missing, because P/E has no meaning
  for a loss-making company.
- **Ties score 50.** If every company has the same value on a component, each
  gets 50 for it.

### Limitations

- **Only one year of history.** A single strong or weak year dominates, and
  results can change noticeably from week to week as the window moves.
- **Scores are relative to these five companies.** A 100 means "best of these
  five over the past year", not "good" in any absolute sense. Adding or removing
  a company changes everyone's scores. With only five companies, one outlier can
  stretch the scale and squeeze the rest together.
- **Dividend Score uses Yahoo's current indicated yield** (annual dividend
  rate ÷ price), not the dividends actually paid during the period. Those are
  shown separately as Dividend Return %.
- **The weights are a judgement call.** 40/30/15/15 has no empirical basis.
  Change them in `config.py` to see how sensitive the rankings are.
- **The inputs are crude.** Trailing P/E ignores growth and one-off items, and
  P/E differs across accounting regimes (US GAAP vs IFRS). Yield ignores whether
  the dividend is sustainable. Volatility treats upside and downside moves the
  same.
- **The data quality is Yahoo's.** Fundamentals can be missing, stale or
  occasionally wrong. Roche (RHHBY) is an OTC ADR, which can trade more thinly
  than the primary listing. `data.py` aligns all price series on a common date
  index so differing trading calendars don't leave gaps in the chart.

## Data source and licensing

Market data comes from Yahoo Finance through the unofficial, open-source
`yfinance` library. yfinance is not affiliated with or endorsed by Yahoo. Data
retrieved through it is intended for **personal, research and educational use
only**. It is **not licensed for commercial use or redistribution**. See Yahoo's
terms of use for your rights to the data itself. Do not use this project to
publish, resell or redistribute Yahoo data. Yahoo may also rate-limit or change
its endpoints without notice, which can make fetches fail until you try again
later.
