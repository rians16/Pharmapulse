"""Clinical pipeline page: company profiles and the cross-company ranking.

Reads the pipeline outputs (``python -m pipeline.assets`` then
``python -m pipeline.conditions``) and the hand-entered probabilities in
``curation/phase_success.json``. Weighting is recomputed on every load, so
edits to that file show up after a rerun of the page; market caps come
from the same cached fetch as the main dashboard.

This page compares risk-weighted pipeline to market cap. It does not
value anything.
"""

import math

import altair as alt
import pandas as pd
import streamlit as st

from pipeline import weighting
from pipeline.conditions import AREAS, ASSET_AREAS_PATH, ASSETS_PATH
from ui import load_universe, performance_chart

st.set_page_config(page_title="PharmaPulse · Pipeline", page_icon="💊", layout="wide")

R = weighting.EXCLUSION_ORDER  # exclusion reasons, in the order they are applied
NO_ONGOING, MARKETED, NO_PHASE, EARLY, NO_AREA, UNWEIGHTED = R
PIPELINE_STATUSES = ("weighted", UNWEIGHTED)  # assets that are pipeline and have an area


# --------------------------------------------------
# Data
# --------------------------------------------------

st.title("Clinical pipeline")
st.caption(
    "Risk-weighted pipeline compared with market cap. Each pipeline asset is weighted by its "
    "likelihood of approval (LOA) from its current phase in its therapeutic area, as entered by hand "
    "in curation/phase_success.json. Not a valuation, forecast or investment advice."
)

missing = [p.name for p in (ASSETS_PATH, ASSET_AREAS_PATH) if not p.exists()]
if missing:
    st.error(
        f"Pipeline outputs not found ({', '.join(missing)}). They are committed under output/; "
        "run `git pull` to get them, or rebuild from the root with `python -m pipeline.fetch`, "
        "`python -m pipeline.assets` and `python -m pipeline.conditions`."
    )
    st.stop()

if st.button("Refresh market data", help="Market caps are cached for an hour with the main dashboard."):
    load_universe.clear()
universe_df, normalized_prices, fetch_errors = load_universe()
for error in fetch_errors:
    st.warning(f"Data problem for {error}")
market_caps = dict(zip(universe_df["Company"], universe_df["Market Cap"]))

cells, problems = weighting.load_probabilities(write=False)
table, companies = weighting.weight_all(cells, market_caps)
assets = pd.DataFrame(table)
assets["probability"] = pd.to_numeric(assets["probability"], errors="coerce")
assets["bucket"] = assets["exclusion_reason"].where(assets["status"] == "excluded", "weighted")

n_cells = len(AREAS) * len(weighting.PHASES)
if not cells:
    st.warning(
        f"No likelihood-of-approval values entered yet (0 of {n_cells} cells in "
        "curation/phase_success.json). Every pipeline asset is unweighted, so risk-weighted "
        "figures show as n/a; asset counts are shown unweighted."
    )
else:
    st.info(f"{len(cells)} of {n_cells} (area, phase) probability cells filled.")
for p in problems:
    st.warning(f"phase_success.json: {p}")


def fmt(x, spec):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else format(x, spec)


def loa_used(rows, label_key):
    """'Oncology 0.050 ×10; ...' for the weighted rows of one group."""
    w = rows[rows["bucket"] == "weighted"]
    if w.empty:
        return ""
    g = w.groupby([label_key, "probability"]).size().reset_index(name="n")
    return "; ".join(f"{r[label_key]} {r['probability']:.3f} ×{r['n']}" for _, r in g.iterrows())


def breakdown(rows, key, order, label_key):
    """Per phase or per area: pipeline assets with an area, weighted, LOA used, risk-weighted."""
    out = []
    for k in order:
        g = rows[(rows[key] == k) & rows["bucket"].isin(PIPELINE_STATUSES)]
        if g.empty:
            continue
        w = g[g["bucket"] == "weighted"]
        out.append({
            key.capitalize(): k,
            "Pipeline assets": len(g),
            "Weighted": len(w),
            "Unweighted (no LOA)": len(g) - len(w),
            "LOA used × assets": loa_used(g, label_key),
            "Risk-weighted assets": round(w["probability"].sum(), 2) if len(w) else None,
        })
    return pd.DataFrame(out)


def table_height(df):
    """Tall enough to show every row without an inner scrollbar."""
    return 38 + 35 * len(df)


def count_chart(df, key, title):
    long = df.melt(id_vars=[key], value_vars=["Weighted", "Unweighted (no LOA)"],
                   var_name="Status", value_name="Assets")
    return (
        alt.Chart(long, title=title)
        .mark_bar()
        .encode(
            y=alt.Y(f"{key}:N", sort=list(df[key]), title=None),
            x=alt.X("Assets:Q", title="Pipeline assets"),
            color=alt.Color("Status:N", scale=alt.Scale(domain=["Weighted", "Unweighted (no LOA)"],
                                                         range=["#1f6fb4", "#b9c6d3"]),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=[f"{key}:N", "Status:N", "Assets:Q"],
        )
    )


# --------------------------------------------------
# Unweighted ranking (needs no probabilities)
# --------------------------------------------------

st.header("Pipeline size per $bn of market cap (unweighted)")
pipe_rows = assets[assets["bucket"].isin(PIPELINE_STATUSES + (NO_AREA, NO_PHASE, EARLY))]
size_rows = []
for c, s in companies.items():
    rows_c = pipe_rows[pipe_rows["company"] == c]
    by_phase_c = rows_c["phase"].value_counts()
    cap = s["market_cap_usd_bn"]
    size_rows.append({
        "Company": c,
        "Pipeline assets": len(rows_c),
        **{p: int(by_phase_c.get(p, 0)) for p in weighting.PHASES},
        "Market cap ($bn)": cap,
        "Pipeline assets per $bn": len(rows_c) / cap if cap else None,
        "Phase 3 assets per $bn": by_phase_c.get("Phase 3", 0) / cap if cap else None,
    })
size = pd.DataFrame(size_rows)
size["Pipeline assets per $bn"] = pd.to_numeric(size["Pipeline assets per $bn"], errors="coerce")
size = size.sort_values(["Pipeline assets per $bn", "Company"], ascending=[False, True], na_position="last")
size.insert(0, "Rank", [str(i) if pd.notna(v) else "–"
                        for i, v in zip(range(1, len(size) + 1), size["Pipeline assets per $bn"])])
size_display = size.copy()
for col, spec in (("Market cap ($bn)", ",.1f"), ("Pipeline assets per $bn", ".3f"), ("Phase 3 assets per $bn", ".3f")):
    size_display[col] = [fmt(v, spec) for v in size[col]]
st.dataframe(size_display, hide_index=True, width="stretch")
st.caption(
    "A plain count: every pipeline asset counts once, whatever its phase or area, so this is not "
    "risk-adjusted. Pipeline assets = the same set as below (ongoing company-led trial, highest phase "
    "1-3), including those without an area. Market cap in USD bn from yfinance."
)

# --------------------------------------------------
# Cross-company ranking
# --------------------------------------------------

st.header("Risk-weighted pipeline per $bn of market cap")
rank_rows = []
for c, s in companies.items():
    ex = s["exclusions"]
    rank_rows.append({
        "Company": c,
        "Risk-weighted per $bn": s["risk_weighted_per_usd_bn"],
        "Risk-weighted assets": s["risk_weighted_assets"],
        "Weighted assets": s["weighted_assets"],
        "Pipeline assets": s["pipeline_assets"],
        "Unweighted (no LOA)": ex[UNWEIGHTED],
        "No area": ex[NO_AREA],
        "No usable phase": ex[NO_PHASE] + ex[EARLY],
        "Market cap ($bn)": s["market_cap_usd_bn"],
    })
ranking = pd.DataFrame(rank_rows)
for col in ("Risk-weighted per $bn", "Risk-weighted assets", "Market cap ($bn)"):
    ranking[col] = pd.to_numeric(ranking[col], errors="coerce")  # None -> blank cell
ranking = ranking.sort_values(
    ["Risk-weighted per $bn", "Company"], ascending=[False, True], na_position="last")
ranked = ranking["Risk-weighted per $bn"].notna()
ranking.insert(0, "Rank", [str(i) if ok else "–" for i, ok in zip(range(1, len(ranking) + 1), ranked)])
display = ranking.copy()
for col, spec in (("Risk-weighted per $bn", ".4f"), ("Risk-weighted assets", ".2f"), ("Market cap ($bn)", ",.1f")):
    display[col] = [fmt(v, spec) for v in ranking[col]]
st.dataframe(display, hide_index=True, width="stretch")
st.caption(
    "Risk-weighted assets = sum of LOA over weighted assets; per $bn = that sum / market cap in USD bn "
    "(yfinance). Pipeline = counted assets with at least one ongoing trial led by the company "
    "(recruiting, active, not yet recruiting, enrolling by invitation; 'active, not recruiting' trials "
    f"started over {weighting.STALE_ACTIVE_YEARS} years ago don't count), highest phase 1-3. Unweighted, no-area and no-phase assets are "
    "pipeline but excluded from the risk-weighted totals. Companies without any weighted asset are not ranked."
)
if not ranked.any():
    st.caption("No company can be ranked until probabilities are entered.")

with st.expander("LOA values in use"):
    if cells:
        used = (assets[assets["bucket"] == "weighted"].groupby(["area", "phase"]).size()
                .rename("Weighted assets").reset_index())
        cell_df = pd.DataFrame([{"area": a, "phase": p, "LOA": v, "Source": src}
                                for (a, p), (v, src) in cells.items()])
        st.dataframe(cell_df.merge(used, on=["area", "phase"], how="left").fillna({"Weighted assets": 0}),
                     hide_index=True, width="stretch")
    else:
        st.write("None entered.")

# --------------------------------------------------
# Company profile
# --------------------------------------------------

st.header("Company profile")
company = st.selectbox("Company", list(companies))
s = companies[company]
rows = assets[assets["company"] == company]
ex = s["exclusions"]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Pipeline assets", s["pipeline_assets"],
          help="Counted assets with an ongoing trial, Phase 1-3")
c2.metric("Risk-weighted assets", fmt(s["risk_weighted_assets"], ".2f"),
          help=f"Sum of LOA over {s['weighted_assets']} weighted assets")
c3.metric("Risk-weighted per $bn", fmt(s["risk_weighted_per_usd_bn"], ".4f"))
c4.metric("Market cap", "n/a" if s["market_cap_usd_bn"] is None else f"${s['market_cap_usd_bn']:,.1f}bn")
st.caption(f"Risk-weighted figures rest on {s['weighted_assets']} of {s['pipeline_assets']} pipeline assets.")

st.subheader("What is counted")
st.markdown(
    f"Of **{s['counted_assets']}** drug assets with ownership evidence for {company}:\n"
    f"- **{ex[NO_ONGOING]}** have no ongoing trial led by {company} (not pipeline)\n"
    f"- **{ex[MARKETED]}** are marketed (highest phase 4; listed below, not in totals)\n"
    f"- **{s['pipeline_assets']}** are pipeline, of which:\n"
    f"    - **{s['weighted_assets']}** are weighted and in the totals\n"
    f"    - **{ex[UNWEIGHTED]}** are unweighted: no LOA entered for their area and phase\n"
    f"    - **{ex[NO_AREA]}** have no therapeutic area (unmapped conditions or a tie between areas)\n"
    f"    - **{ex[NO_PHASE] + ex[EARLY]}** have no usable phase (none recorded, or Early Phase 1)"
)
if s["unweighted_cells"]:
    st.caption("Unweighted by (area / phase): "
               + "; ".join(f"{k} ×{v}" for k, v in s["unweighted_cells"].items()))

by_phase = breakdown(rows, "phase", weighting.PHASES, "area")
by_area = breakdown(rows, "area", AREAS, "phase")
left, right = st.columns(2)
with left:
    st.subheader("Pipeline by phase")
    if by_phase.empty:
        st.write("No pipeline assets with an area.")
    else:
        st.altair_chart(count_chart(by_phase, "Phase", ""), width="stretch")
        st.dataframe(by_phase, hide_index=True, width="stretch", height=table_height(by_phase))
with right:
    st.subheader("Pipeline by area")
    if by_area.empty:
        st.write("No pipeline assets with an area.")
    else:
        st.altair_chart(count_chart(by_area, "Area", ""), width="stretch")
        st.dataframe(by_area, hide_index=True, width="stretch", height=table_height(by_area))
st.caption("Counts cover pipeline assets with an area; 'LOA used × assets' lists each LOA value and how "
           "many assets it weights.")

st.subheader("Share price")
if company in normalized_prices.columns:
    st.caption("Total return (price plus dividends), indexed to 100 at the start of the period.")
    st.altair_chart(performance_chart(normalized_prices[[company]]), width="stretch")
else:
    st.write("No price history loaded.")

columns = {"preferred_name": "Asset", "phase": "Phase", "area": "Area", "probability": "LOA",
           "source": "LOA source", "bucket": "Status", "ongoing_trials": "Ongoing trials",
           "trial_count": "Trials"}
with st.expander(f"Pipeline assets ({s['pipeline_assets']})"):
    pipe = rows[~rows["bucket"].isin([NO_ONGOING, MARKETED])]
    st.dataframe(pipe[list(columns)].rename(columns=columns)
                 .sort_values(["Phase", "Trials"], ascending=[False, False]),
                 hide_index=True, width="stretch")
with st.expander(f"Marketed, not in totals ({ex[MARKETED]})"):
    st.dataframe(rows[rows["bucket"] == MARKETED][["preferred_name", "area", "ongoing_trials", "trial_count"]]
                 .rename(columns=columns), hide_index=True, width="stretch")

st.caption(
    "Source: ClinicalTrials.gov API v2, interventional trials with a site in the US, Canada or Mexico, "
    "under the curated sponsor names in curation/sponsors.json. Drugs without ownership evidence, "
    "combinations and possible duplicates are in the review queue (curation/unmatched_drugs.csv) and not "
    "counted here."
)
