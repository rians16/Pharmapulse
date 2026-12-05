"""Fetch and cache interventional trials for every curated sponsor variant.

For each parent company in ``curation/sponsors.json`` and each of its
sponsor-name variants, this pages through ``GET /studies`` for
interventional trials (with a site in ``config.CTGOV_LOCATION_COUNTRIES``)
that list the variant as lead sponsor OR collaborator, and stores every page
exactly as the API returned it.

Cache layout
------------
::

    cache/trials/<company>/<variant-slug>/<YYYY-MM-DD>/
        manifest.json     # request params, timestamps, counts, completeness
        page_0001.json    # raw response bodies, unmodified
        page_0002.json
        ...

The variant slug is a readable prefix plus a short hash of the exact
variant string, so similar names never collide.

A fetch is written to a temporary directory and renamed into place only
after the last page arrived and the study count matched the API's
``totalCount``, so a partial fetch never looks like a cache hit. A cached
fetch is reused only if it was made with the same request parameters;
changing e.g. the country filter makes it a cache miss.

Re-runs read the cache. ``--refresh`` fetches again into today's
directory; older dates are kept.

Matching
--------
The API's text search is not exact: a query for "Sanofi" also returns
trials sponsored by "Genzyme, a Sanofi Company". The raw cache keeps those
responses as-is. ``load_trials`` applies the exact match: a trial belongs to
a company only if one of its variants is the lead sponsor (role "lead") or a
collaborator (role "collaborator") verbatim.

Usage (from the repository root)::

    python -m pipeline.fetch                    # use cache where valid
    python -m pipeline.fetch --refresh          # re-fetch everything
    python -m pipeline.fetch --company Sanofi   # one company
"""

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import config
from pipeline import ctgov

ROOT = Path(__file__).resolve().parent.parent
SPONSORS_PATH = ROOT / "curation" / "sponsors.json"
CACHE_DIR = ROOT / "cache" / "trials"
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --------------------------------------------------
# Curation input
# --------------------------------------------------

def load_sponsors(path=SPONSORS_PATH):
    """Return {company: {"ticker": str, "variants": [str, ...]}}."""
    with open(path, encoding="utf-8") as fh:
        companies = json.load(fh)["companies"]
    return {
        name: {"ticker": entry.get("ticker"), "variants": list(entry["variants"])}
        for name, entry in companies.items()
    }


# --------------------------------------------------
# Request construction
# --------------------------------------------------

def _slug(text, max_len=48):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:max_len].strip("-")


def variant_key(variant):
    """Directory name for a sponsor variant: readable slug + 8-char hash."""
    digest = hashlib.sha1(variant.encode("utf-8")).hexdigest()[:8]
    return f"{_slug(variant)}--{digest}"


def _essie_phrase(text):
    """Quote text as an Essie phrase, escaping embedded quotes."""
    return '"' + text.replace('"', '\\"') + '"'


def request_params(variant):
    """The /studies parameters for one sponsor variant (minus paging)."""
    phrase = _essie_phrase(variant)
    parts = [
        "AREA[StudyType]INTERVENTIONAL",
        f"(AREA[LeadSponsorName]{phrase} OR AREA[CollaboratorName]{phrase})",
    ]
    if config.CTGOV_LOCATION_COUNTRIES:
        countries = " OR ".join(_essie_phrase(c) for c in config.CTGOV_LOCATION_COUNTRIES)
        parts.append(f"AREA[LocationCountry]({countries})")
    params = {
        "format": "json",
        "filter.advanced": " AND ".join(parts),
        "pageSize": config.CTGOV_PAGE_SIZE,
        "countTotal": "true",
    }
    if config.CTGOV_FETCH_FIELDS:
        params["fields"] = ",".join(config.CTGOV_FETCH_FIELDS)
    return params


# --------------------------------------------------
# Cache
# --------------------------------------------------

def _variant_dir(company, variant):
    return CACHE_DIR / _slug(company) / variant_key(variant)


def latest_valid_fetch(company, variant, params=None):
    """Most recent complete cached fetch made with these params, or None."""
    params = request_params(variant) if params is None else params
    vdir = _variant_dir(company, variant)
    if not vdir.is_dir():
        return None
    for date_dir in sorted((d for d in vdir.iterdir() if DATE_DIR.match(d.name)), reverse=True):
        manifest_path = date_dir / "manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("complete") and manifest.get("params") == params:
            return date_dir
    return None


def fetch_variant(company, variant, today=None):
    """Fetch every page for one variant into today's cache directory.

    Returns the manifest. Raises if the API call fails or the page count
    does not add up; nothing is left in place in that case.
    """
    today = today or dt.date.today().isoformat()
    params = request_params(variant)
    final_dir = _variant_dir(company, variant) / today
    tmp_dir = final_dir.with_name(today + ".partial")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)

    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    version = ctgov.get("/version")
    pages, studies_returned, total_count = 0, 0, None
    try:
        for text, page in ctgov.iter_raw_pages(params):
            pages += 1
            (tmp_dir / f"page_{pages:04d}.json").write_text(text, encoding="utf-8")
            studies_returned += len(page.get("studies", []))
            if pages == 1:
                total_count = page.get("totalCount")
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    if total_count is not None and studies_returned != total_count:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError(
            f"{variant!r}: received {studies_returned} studies but totalCount was {total_count}"
        )

    manifest = {
        "company": company,
        "sponsor_variant": variant,
        "endpoint": config.CTGOV_API_BASE + "/studies",
        "params": params,
        "fetched_at": started,
        "api_version": version.get("apiVersion"),
        "data_timestamp": version.get("dataTimestamp"),
        "pages": pages,
        "total_count": total_count,
        "studies_returned": studies_returned,
        "complete": True,
    }
    (tmp_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if final_dir.exists():
        shutil.rmtree(final_dir)
    tmp_dir.rename(final_dir)
    return manifest


def ensure_cached(company, variant, refresh=False):
    """Return (cache_dir, source) where source is "cache" or "api"."""
    if not refresh:
        cached = latest_valid_fetch(company, variant)
        if cached is not None:
            return cached, "cache"
    fetch_variant(company, variant)
    return latest_valid_fetch(company, variant), "api"


# --------------------------------------------------
# Reading the cache (used by everything downstream)
# --------------------------------------------------

def iter_cached_studies(cache_dir):
    """Yield every study in one cached fetch, in page order."""
    for page_path in sorted(Path(cache_dir).glob("page_*.json")):
        page = json.loads(page_path.read_text(encoding="utf-8"))
        yield from page.get("studies", [])


def sponsor_names(study):
    """Return (lead_sponsor_name, [collaborator_names]) for a study."""
    module = study.get("protocolSection", {}).get("sponsorCollaboratorsModule", {})
    lead = (module.get("leadSponsor") or {}).get("name")
    collaborators = [c.get("name") for c in module.get("collaborators") or [] if c.get("name")]
    return lead, collaborators


def load_trials(company, sponsors=None):
    """Trials for one company from the cache, matched exactly.

    Returns {nct_id: {"study": raw study dict, "role": "lead" | "collaborator",
    "matched_variants": [variant, ...]}}. A trial is "lead" if any of the
    company's variants is its lead sponsor. Variants with no valid cached
    fetch are skipped and reported on stderr; run ``python -m pipeline.fetch``.
    """
    sponsors = load_sponsors() if sponsors is None else sponsors
    variants = sponsors[company]["variants"]
    variant_set = set(variants)
    trials = {}
    for variant in variants:
        cache_dir = latest_valid_fetch(company, variant)
        if cache_dir is None:
            print(f"warning: no cached fetch for {company} / {variant!r}", file=sys.stderr)
            continue
        for study in iter_cached_studies(cache_dir):
            nct = study["protocolSection"]["identificationModule"]["nctId"]
            if nct in trials:
                continue
            lead, collaborators = sponsor_names(study)
            matched = [v for v in variants if v == lead or v in collaborators]
            if not matched:
                continue  # text-search hit for a different sponsor string
            trials[nct] = {
                "study": study,
                "role": "lead" if lead in variant_set else "collaborator",
                "matched_variants": matched,
            }
    return trials


# --------------------------------------------------
# CLI
# --------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--refresh", action="store_true",
                        help="re-fetch from the API even if a valid cache exists")
    parser.add_argument("--company", action="append",
                        help="limit to this company (repeatable); default: all in sponsors.json")
    args = parser.parse_args(argv)

    sponsors = load_sponsors()
    companies = args.company or list(sponsors)
    unknown = [c for c in companies if c not in sponsors]
    if unknown:
        parser.error(f"not in {SPONSORS_PATH.name}: {', '.join(unknown)}")

    failures = []
    for company in companies:
        variants = sponsors[company]["variants"]
        print(f"\n{company}: {len(variants)} sponsor variants")
        for variant in variants:
            try:
                cache_dir, source = ensure_cached(company, variant, args.refresh)
            except Exception as exc:  # keep going; report at the end
                failures.append((company, variant, exc))
                print(f"  FAILED  {variant}: {exc}")
                continue
            manifest = json.loads((cache_dir / "manifest.json").read_text(encoding="utf-8"))
            print(f"  {source:<5}  {manifest['studies_returned']:>5} studies  "
                  f"{manifest['fetched_at'][:10]}  {variant}")

        trials = load_trials(company, sponsors)
        lead = sum(1 for t in trials.values() if t["role"] == "lead")
        print(f"  => {len(trials)} distinct trials matched exactly: "
              f"{lead} as lead sponsor, {len(trials) - lead} as collaborator only")

    if failures:
        print(f"\n{len(failures)} variant(s) failed; re-run to retry.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
