"""Minimal client for the ClinicalTrials.gov REST API v2.

Written against the OpenAPI spec at https://clinicaltrials.gov/api/oas/v2
(API version 2.0.5), not from older examples: the classic API was retired in
June 2024.

Pagination (from the spec): ``GET /studies`` returns at most ``pageSize``
studies (coerced to <= 1000) plus a ``nextPageToken``. Pass that token as
``pageToken`` with otherwise identical parameters to get the next page; the
last page has no token. A page may have an empty ``studies`` array, so the
loop stops on a missing token, never on an empty page.

Every request is preceded by a fixed delay, so callers can loop freely.
"""

import json
import time

import requests

import config

USER_AGENT = "PharmaPulse/0.1 (research script; python-requests)"
RETRY_STATUSES = {429, 500, 502, 503, 504}

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
_last_request_at = 0.0


def _throttle():
    global _last_request_at
    wait = config.CTGOV_REQUEST_DELAY_SECONDS - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def get(path, params=None):
    """GET ``CTGOV_API_BASE + path`` and return parsed JSON."""
    return json.loads(get_text(path, params))


def get_text(path, params=None):
    """GET ``CTGOV_API_BASE + path`` and return the response body unmodified.

    Retries 429/5xx and network errors with exponential backoff; raises
    ``requests.HTTPError`` for other error statuses (e.g. 400 bad query).
    """
    url = config.CTGOV_API_BASE + path
    for attempt in range(config.CTGOV_RETRIES + 1):
        _throttle()
        try:
            resp = _session.get(url, params=params, timeout=config.CTGOV_TIMEOUT_SECONDS)
        except requests.RequestException:
            if attempt == config.CTGOV_RETRIES:
                raise
        else:
            if resp.status_code not in RETRY_STATUSES or attempt == config.CTGOV_RETRIES:
                resp.raise_for_status()
                resp.encoding = "utf-8"  # the API serves UTF-8 JSON
                return resp.text
        time.sleep(2 ** attempt)


def iter_raw_pages(params):
    """Yield (body_text, parsed_page) for each page of ``GET /studies``.

    ``body_text`` is the response exactly as received, for caching.
    ``params`` must not contain ``pageToken``; it is managed here.
    """
    params = dict(params)
    params.setdefault("pageSize", config.CTGOV_PAGE_SIZE)
    params.setdefault("format", "json")
    token = None
    while True:
        page_params = dict(params, pageToken=token) if token else params
        text = get_text("/studies", page_params)
        page = json.loads(text)
        yield text, page
        token = page.get("nextPageToken")
        if not token:
            return


def iter_pages(params):
    """Yield each page (parsed JSON dict) of ``GET /studies`` for params."""
    for _, page in iter_raw_pages(params):
        yield page


def iter_studies(params):
    """Yield every study across all pages for params."""
    for page in iter_pages(params):
        yield from page.get("studies", [])
