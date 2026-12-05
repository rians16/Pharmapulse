"""Discover the sponsor-name strings a company's trials are filed under.

Trials are attributed to whatever legal entity sponsored them, so one
company's work is spread across name variants, subsidiaries and acquired
firms. This script reports what the registry actually contains; it does not
decide which strings belong to which parent. That is a manual curation step
(``curation/sponsors.json``).

How it searches
---------------
For each search term it pages through ``GET /studies`` with
``query.spons=<term>``. Per the API's Search Areas page, that searches
LeadSponsorName, CollaboratorName and OrgFullName (the organisation that
submitted the record), with the default "Relaxation" matching that can also
hit partial terms. Interventional studies only by default, since that is
what the pipeline uses, and only trials with a site in
``config.CTGOV_LOCATION_COUNTRIES`` (``--all-locations`` lifts that).

What it reports
---------------
Every distinct lead-sponsor and collaborator string on the matched trials,
with its agency class and how many matched trials list it as lead sponsor,
as collaborator, and in total (a trial is counted once per string).
``contains_term`` flags strings that contain a search term as text; it is a
reading aid, not a judgement that the string belongs to the company.

Trials that matched the search but list no sponsor or collaborator
containing a search term are counted separately ("indirect matches"):
typically the company only appears as the submitting organisation, or the
match came from looser text matching.

Usage (from the repository root)::

    python -m pipeline.discover_sponsors "Eli Lilly"
    python -m pipeline.discover_sponsors GSK --term GlaxoSmithKline
    python -m pipeline.discover_sponsors --config        # every company in config.py

Full results are written to ``curation/sponsor_discovery/<company>.csv``.
"""

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import config
from pipeline import ctgov

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "curation" / "sponsor_discovery"
FIELDS = ["NCTId", "LeadSponsorName", "LeadSponsorClass",
          "CollaboratorName", "CollaboratorClass"]
INTERVENTIONAL = "AREA[StudyType]INTERVENTIONAL"


def location_filter(countries):
    """Essie expression: at least one site in any of the given countries."""
    quoted = " OR ".join(f'"{c}"' for c in countries)
    return f"AREA[LocationCountry]({quoted})"


def build_filter(interventional_only=True, countries=None):
    """Combine the study-type and location filters into one filter.advanced."""
    parts = []
    if interventional_only:
        parts.append(INTERVENTIONAL)
    if countries:
        parts.append(location_filter(countries))
    return " AND ".join(parts) or None
CSV_COLUMNS = ["sponsor_name", "agency_class", "trials_as_lead",
               "trials_as_collaborator", "trials_total", "contains_term"]


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _sponsors(study):
    """Return (lead, [collaborators]) as (name, class) tuples from one study."""
    module = study.get("protocolSection", {}).get("sponsorCollaboratorsModule", {})
    lead = module.get("leadSponsor") or {}
    collaborators = module.get("collaborators") or []
    as_tuple = lambda s: ((s.get("name") or "").strip(), s.get("class") or "")
    return as_tuple(lead), [as_tuple(c) for c in collaborators]


def search(terms, interventional_only=True, countries=None):
    """Fetch every trial matching any term. Returns {nct_id: study}."""
    advanced = build_filter(interventional_only, countries)
    studies = {}
    for term in terms:
        params = {"query.spons": term, "fields": ",".join(FIELDS)}
        if advanced:
            params["filter.advanced"] = advanced
        for study in ctgov.iter_studies(params):
            nct = study["protocolSection"]["identificationModule"]["nctId"]
            studies[nct] = study
    return studies


def tally(studies, terms):
    """Aggregate sponsor strings over studies.

    Returns (rows, indirect_count): rows sorted by trials_total desc.
    """
    lowered = [t.lower() for t in terms]
    contains = lambda name: any(t in name.lower() for t in lowered)

    lead_trials = defaultdict(set)
    collab_trials = defaultdict(set)
    classes = defaultdict(set)
    indirect = 0

    for nct, study in studies.items():
        (lead_name, lead_class), collaborators = _sponsors(study)
        if lead_name:
            lead_trials[lead_name].add(nct)
            classes[lead_name].add(lead_class)
        for name, cls in collaborators:
            if name:
                collab_trials[name].add(nct)
                classes[name].add(cls)
        names = [lead_name] + [n for n, _ in collaborators]
        if not any(contains(n) for n in names if n):
            indirect += 1

    rows = []
    for name in set(lead_trials) | set(collab_trials):
        rows.append({
            "sponsor_name": name,
            "agency_class": "/".join(sorted(c for c in classes[name] if c)),
            "trials_as_lead": len(lead_trials[name]),
            "trials_as_collaborator": len(collab_trials[name]),
            "trials_total": len(lead_trials[name] | collab_trials[name]),
            "contains_term": "yes" if contains(name) else "",
        })
    rows.sort(key=lambda r: (-r["trials_total"], r["sponsor_name"].lower()))
    return rows, indirect


def write_csv(rows, company):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{_slug(company)}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def print_report(company, terms, studies, rows, indirect, top, countries=None):
    print("=" * 96)
    print(f"{company}   search terms: {', '.join(repr(t) for t in terms)}")
    print(f"trials with a site in: {', '.join(countries) if countries else 'any country'}")
    print(f"matched trials: {len(studies)}   distinct sponsor/collaborator strings: {len(rows)}"
          f"   indirect matches: {indirect}")
    print("=" * 96)
    header = f"{'lead':>5} {'collab':>6} {'total':>6}  {'class':<10} {'term?':<5} sponsor string"
    print(header)
    print("-" * len(header))
    shown = rows if top is None else rows[:top]
    for r in shown:
        print(f"{r['trials_as_lead']:>5} {r['trials_as_collaborator']:>6} {r['trials_total']:>6}  "
              f"{r['agency_class']:<10} {r['contains_term']:<5} {r['sponsor_name']}")
    if len(shown) < len(rows):
        print(f"... {len(rows) - len(shown)} more strings in the CSV")


def discover(company, extra_terms=(), interventional_only=True, top=40,
             countries=config.CTGOV_LOCATION_COUNTRIES):
    terms = [company, *extra_terms]
    studies = search(terms, interventional_only, countries)
    rows, indirect = tally(studies, terms)
    print_report(company, terms, studies, rows, indirect, top, countries)
    path = write_csv(rows, company)
    print(f"full list: {path.relative_to(OUTPUT_DIR.parent.parent)}\n")
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("company", nargs="?", help="company name to search for")
    parser.add_argument("--term", action="append", default=[],
                        help="additional search term (repeatable), e.g. a former name")
    parser.add_argument("--config", action="store_true",
                        help="run for every company name in config.COMPANIES")
    parser.add_argument("--all-study-types", action="store_true",
                        help="include observational and expanded-access records")
    parser.add_argument("--all-locations", action="store_true",
                        help="ignore config.CTGOV_LOCATION_COUNTRIES (any site country)")
    parser.add_argument("--top", type=int, default=40,
                        help="rows to print per company (0 = all; CSV always has all)")
    args = parser.parse_args(argv)

    if not args.company and not args.config:
        parser.error("give a company name or --config")
    top = None if args.top == 0 else args.top
    interventional_only = not args.all_study_types

    companies = list(config.COMPANIES.values()) if args.config else [args.company]
    countries = None if args.all_locations else config.CTGOV_LOCATION_COUNTRIES
    for company in companies:
        discover(company, args.term, interventional_only, top, countries)


if __name__ == "__main__":
    main()
