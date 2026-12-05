"""Risk-weight each company's clinical pipeline.

Each pipeline asset is weighted by its likelihood of approval (LOA) from
its current phase, for its therapeutic area, as entered by hand in
``curation/phase_success.json``. This module never supplies a probability
itself: an empty cell leaves the asset unweighted, and it is reported and
excluded from the totals. There is no default.

Which assets count (decisions of 2026-12-05)
--------------------------------------------
Starting from the counted assets in ``output/assets.json`` (Stage 3), each
asset is checked in this order and the first reason that applies excludes
it:

1. No ongoing trial: none of its trials is recruiting, active (not
   recruiting), not yet recruiting or enrolling by invitation with the
   company as LEAD sponsor; "active, not recruiting" trials that started
   more than STALE_ACTIVE_YEARS (5) years ago don't count. Not pipeline.
2. Marketed: its highest phase is Phase 4. Reported separately.
3. No phase recorded on any of its trials.
4. Early Phase 1: phase_success.json has no Early Phase 1 rows.
5. No therapeutic area (``output/asset_areas.json``, Stage 4).
6. No usable probability for its (area, phase): "unweighted". A cell is
   usable only with a number in [0, 1] and a non-empty source.

The phase is the asset's highest phase over all its non-withdrawn trials
(as in Stage 3), not only its ongoing ones.

Per company it reports the risk-weighted asset count (sum of LOA over
weighted assets), split by phase and by area, each with the asset count
behind it, and the risk-weighted count per billion US dollars of market
cap. Market cap comes from the existing price layer (``data.py``,
yfinance). No valuation of any kind is made.

Usage (from the repository root, after pipeline.assets and pipeline.conditions)::

    python -m pipeline.weighting
"""

import argparse
import csv
import datetime as dt
import json
import math
import sys
from collections import defaultdict

from pipeline.conditions import AREAS, ASSET_AREAS_PATH, ASSETS_PATH
from pipeline.fetch import ROOT, load_sponsors

PHASE_SUCCESS_PATH = ROOT / "curation" / "phase_success.json"
SUMMARY_PATH = ROOT / "output" / "pipeline_weighted.json"
ASSET_TABLE_PATH = ROOT / "output" / "pipeline_assets.csv"

PHASES = ["Phase 1", "Phase 2", "Phase 3"]
ONGOING = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION"}
# "Active, not recruiting" trials that started longer ago than this no longer
# make a drug ongoing: long-running platform trials keep that status for
# years after the sponsor has dropped a drug (decision of 2026-12-05).
STALE_ACTIVE_YEARS = 5


def is_ongoing(trial, today=None):
    """A trial keeps its drug in the pipeline only if it is ongoing, the
    company is its LEAD sponsor (collaborator-only trials don't count), and
    it is not an "active, not recruiting" trial that started more than
    STALE_ACTIVE_YEARS ago. Recruiting trials count whatever their age."""
    if trial["status"] not in ONGOING or trial.get("role") != "lead":
        return False
    if trial["status"] == "ACTIVE_NOT_RECRUITING":
        today = today or dt.date.today()
        start = trial.get("start") or ""
        cutoff = f"{today.year - STALE_ACTIVE_YEARS:04d}-{today.month:02d}"
        if start and start[:7] < cutoff:
            return False
    return True

EXCLUSION_ORDER = [
    "no ongoing trial",
    "marketed (Phase 4)",
    "no phase recorded",
    "Early Phase 1 (no row in phase_success.json)",
    "no therapeutic area",
    "unweighted: no usable probability in phase_success.json",
]

FORMAT_NOTE = [
    "Likelihood of approval (LOA) from the given phase, per therapeutic area. Fill in by hand.",
    "probability: a number between 0 and 1 (e.g. 0.1 for 10%), or null. null = asset unweighted and excluded from totals; no default is ever applied.",
    "source: where the number comes from, e.g. 'BIO Clinical Development Success Rates 2011-2020, Fig. X' or 'Wong, Siah & Lo 2019, Table Y'.",
    "Rows are added for any missing (area, phase) pair by `python -m pipeline.weighting`; filled rows are never changed.",
]


# --------------------------------------------------
# phase_success.json
# --------------------------------------------------

def ensure_phase_success(path=PHASE_SUCCESS_PATH):
    """Create the file, or add rows for missing (area, phase) pairs. Returns the rows."""
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"] if path.exists() else []
    have = {(r["area"], r["phase"]) for r in rows}
    added = [{"area": a, "phase": p, "probability": None, "source": ""}
             for a in AREAS for p in PHASES if (a, p) not in have]
    if added or not path.exists():
        rows = rows + added
        order = {(a, p): i for i, (a, p) in enumerate((a, p) for a in AREAS for p in PHASES)}
        rows.sort(key=lambda r: order.get((r["area"], r["phase"]), len(order)))
        doc = {"_format": FORMAT_NOTE, "rows": rows}
        path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return rows


def load_probabilities(path=PHASE_SUCCESS_PATH, write=True):
    """{(area, phase): (probability, source)} for usable cells, plus problems.

    With write=True (the CLI) missing rows are first added to the curation
    file; the dashboard reads with write=False and never changes it.
    """
    if write and path == PHASE_SUCCESS_PATH:
        rows = ensure_phase_success(path)
    elif path.exists():
        rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    else:
        rows = []
    cells, problems = {}, []
    for r in rows:
        p = r.get("probability")
        if p is None or p == "":
            continue
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 1:
            problems.append(f"{r['area']} / {r['phase']}: probability {p!r} is not a number in [0, 1] (not used)")
            continue
        if not str(r.get("source", "")).strip():
            problems.append(f"{r['area']} / {r['phase']}: probability given without a source (not used)")
            continue
        cells[(r["area"], r["phase"])] = (float(p), r.get("source", ""))
    return cells, problems


# --------------------------------------------------
# Weighting
# --------------------------------------------------

def classify_asset(asset, area_row, cells):
    """Return (reason or None, area, phase, probability, source)."""
    area = area_row["area"] if area_row else None
    phase = asset["highest_phase"]
    if not any(is_ongoing(t) for t in asset["trials"]):
        return EXCLUSION_ORDER[0], area, phase, None, ""
    if phase == "Phase 4":
        return EXCLUSION_ORDER[1], area, phase, None, ""
    if phase is None:
        return EXCLUSION_ORDER[2], area, phase, None, ""
    if phase not in PHASES:
        return EXCLUSION_ORDER[3], area, phase, None, ""
    if area is None:
        return EXCLUSION_ORDER[4], area, phase, None, ""
    if (area, phase) not in cells:
        return EXCLUSION_ORDER[5], area, phase, None, ""
    prob, source = cells[(area, phase)]
    return None, area, phase, prob, source


def weight_all(cells, market_caps):
    assets = [a for a in json.loads(ASSETS_PATH.read_text(encoding="utf-8")) if a["status"] == "counted"]
    areas = {(r["company"], r["asset_id"]): r for r in json.loads(ASSET_AREAS_PATH.read_text(encoding="utf-8"))}

    table, companies = [], {}
    for a in assets:
        reason, area, phase, prob, source = classify_asset(a, areas.get((a["company"], a["asset_id"])), cells)
        table.append({
            "company": a["company"], "asset_id": a["asset_id"], "preferred_name": a["preferred_name"],
            "phase": phase or "", "area": area or "", "probability": "" if prob is None else prob,
            "source": source, "status": "weighted" if reason is None else "excluded",
            "exclusion_reason": reason or "",
            "ongoing_trials": sum(1 for t in a["trials"] if is_ongoing(t)),
            "trial_count": a["trial_count"],
        })

    for company in dict.fromkeys(r["company"] for r in table):
        rows = [r for r in table if r["company"] == company]
        weighted = [r for r in rows if r["status"] == "weighted"]
        excluded = {reason: sum(1 for r in rows if r["exclusion_reason"] == reason) for reason in EXCLUSION_ORDER}
        unweighted_cells = defaultdict(int)
        for r in rows:
            if r["exclusion_reason"] == EXCLUSION_ORDER[5]:
                unweighted_cells[f"{r['area']} / {r['phase']}"] += 1
        no_area_pipeline = sum(1 for r in rows if r["exclusion_reason"] == EXCLUSION_ORDER[4])

        def split(key, order):
            out = {}
            for k in order:
                rs = [r for r in weighted if r[key] == k]
                pipe = sum(1 for r in rows if r[key] == k and r["exclusion_reason"] in ("", EXCLUSION_ORDER[5]))
                if pipe:
                    out[k] = {"weighted_assets": len(rs), "pipeline_assets_with_area": pipe,
                              "risk_weighted": round(sum(r["probability"] for r in rs), 4),
                              "cells": sorted({(r["area"], r["phase"], r["probability"], r["source"])
                                               for r in rs})}
            return out

        rw = sum(r["probability"] for r in weighted)
        cap = market_caps.get(company, math.nan)
        cap_bn = cap / 1e9 if cap and not math.isnan(cap) else None
        pipeline = len(rows) - excluded[EXCLUSION_ORDER[0]] - excluded[EXCLUSION_ORDER[1]]
        companies[company] = {
            "counted_assets": len(rows),
            "pipeline_assets": pipeline,
            "weighted_assets": len(weighted),
            "risk_weighted_assets": round(rw, 4) if weighted else None,
            "market_cap_usd_bn": round(cap_bn, 2) if cap_bn else None,
            "risk_weighted_per_usd_bn": round(rw / cap_bn, 6) if weighted and cap_bn else None,
            "by_phase": split("phase", PHASES),
            "by_area": split("area", AREAS),
            "exclusions": excluded,
            "unweighted_cells": dict(sorted(unweighted_cells.items(), key=lambda kv: -kv[1])),
            "pipeline_assets_without_area": no_area_pipeline,
        }
    return table, companies


def fetch_market_caps():
    """{company: market cap in USD} from the price layer (live yfinance)."""
    import data  # deferred: pulls in yfinance/pandas
    sponsors = load_sponsors()
    caps = {}
    for company, entry in sponsors.items():
        c = data.fetch_company(entry["ticker"], company)
        caps[company] = c.market_cap
        if c.errors or math.isnan(c.market_cap):
            print(f"warning: {company} ({entry['ticker']}): market cap unavailable {c.errors}", file=sys.stderr)
    return caps


def write_outputs(table, companies, cells, problems):
    SUMMARY_PATH.parent.mkdir(exist_ok=True)
    doc = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "method": "risk_weighted = sum over weighted pipeline assets of LOA(area, phase) from "
                  "curation/phase_success.json; per USD bn = risk_weighted / market cap (USD bn, yfinance). "
                  "Pipeline = counted assets with an ongoing trial, excluding Phase 4. "
                  "Unweighted and unmapped assets are excluded from totals and counted under exclusions.",
        "filled_cells": len(cells),
        "cell_problems": problems,
        "companies": companies,
    }
    SUMMARY_PATH.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(ASSET_TABLE_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)


def print_report(companies, cells, problems):
    print(f"phase_success.json: {len(cells)} of {len(AREAS) * len(PHASES)} cells filled")
    for p in problems:
        print(f"  problem: {p}")
    print(f"\n{'company':<12} {'counted':>7} {'no-ongoing':>10} {'marketed':>8} {'pipeline':>8} "
          f"{'no-area':>7} {'unweighted':>10} {'weighted':>8} {'risk-wtd':>8} {'cap $bn':>8} {'rw/$bn':>8}")
    for c, s in companies.items():
        ex = s["exclusions"]
        rw = "n/a" if s["risk_weighted_assets"] is None else f"{s['risk_weighted_assets']:.2f}"
        per = "n/a" if s["risk_weighted_per_usd_bn"] is None else f"{s['risk_weighted_per_usd_bn']:.4f}"
        cap = "n/a" if s["market_cap_usd_bn"] is None else f"{s['market_cap_usd_bn']:.1f}"
        print(f"{c:<12} {s['counted_assets']:>7} {ex[EXCLUSION_ORDER[0]]:>10} {ex[EXCLUSION_ORDER[1]]:>8} "
              f"{s['pipeline_assets']:>8} {ex[EXCLUSION_ORDER[4]]:>7} {ex[EXCLUSION_ORDER[5]]:>10} "
              f"{s['weighted_assets']:>8} {rw:>8} {cap:>8} {per:>8}")
        other = ex[EXCLUSION_ORDER[2]] + ex[EXCLUSION_ORDER[3]]
        if other:
            print(f"{'':<12} + {other} pipeline asset(s) with no usable phase")
    print(f"\nwrote {SUMMARY_PATH.relative_to(ROOT)} and {ASSET_TABLE_PATH.relative_to(ROOT)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--phase-success", help="read probabilities from this file instead (testing)")
    args = parser.parse_args(argv)
    path = PHASE_SUCCESS_PATH if not args.phase_success else __import__("pathlib").Path(args.phase_success)
    cells, problems = load_probabilities(path)
    table, companies = weight_all(cells, fetch_market_caps())
    write_outputs(table, companies, cells, problems)
    print_report(companies, cells, problems)
    return 0


if __name__ == "__main__":
    sys.exit(main())
