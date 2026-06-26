# scrapers/search.py
# Multi-source search engine module with priority cascade:
#   1. Google Custom Search API  (GOOGLE_API_KEY + GOOGLE_CSE_ID env vars)
#   2. Bing Search API            (BING_API_KEY env var)
#   3. googlesearch-python        (library fallback, no key needed)
#   4. Bing HTML scraping         (no key needed)
#   5. Seed URLs from config      (last resort — always appended if provided)
#
# Returns list[dict] with keys: url, source_platform, snippet.
# LinkedIn company pages are captured (not scrape-targeted).
# Personal LinkedIn profiles (/in/...) are silently dropped.

import base64
import logging
import random
import time
import urllib.parse
from typing import Optional

import requests
from bs4 import BeautifulSoup

import config

logger = logging.getLogger(__name__)

# Type alias for search result entries
SearchResult = dict  # {url: str, source_platform: str, snippet: str}


# ---------------------------------------------------------------------------
# URL classification helpers
# ---------------------------------------------------------------------------

def _is_linkedin_company(url: str) -> bool:
    parsed = urllib.parse.urlparse(url.lower())
    host = parsed.netloc.lstrip("www.")
    return host == "linkedin.com" and parsed.path.startswith("/company/")


def _is_linkedin_personal(url: str) -> bool:
    parsed = urllib.parse.urlparse(url.lower())
    host = parsed.netloc.lstrip("www.")
    return host == "linkedin.com" and parsed.path.startswith("/in/")


def _is_blacklisted(url: str) -> bool:
    """
    Return True if the URL should be completely skipped.

    LinkedIn company pages are NOT blacklisted here — they are captured
    separately with source_platform='LinkedIn' and never scraped.
    LinkedIn personal profiles ARE silently dropped.
    """
    try:
        parsed = urllib.parse.urlparse(url.lower())
        host = parsed.netloc.lstrip("www.")
        path = parsed.path

        # Drop personal LinkedIn profiles immediately
        if _is_linkedin_personal(url):
            return True

        # LinkedIn company pages pass through (captured, not scraped)
        if _is_linkedin_company(url):
            return False

        # Standard domain blacklist
        if any(host == bl or host.endswith("." + bl) for bl in config.BLACKLISTED_DOMAINS):
            return True

        # Path-pattern blacklist (articles, blogs, news, etc.)
        if any(pattern in path for pattern in config.BLACKLISTED_URL_PATTERNS):
            return True

    except Exception:
        pass

    return False


def _make_result(url: str, source_platform: str, snippet: str = "") -> SearchResult:
    if _is_linkedin_company(url):
        return {"url": url, "source_platform": "LinkedIn", "snippet": snippet}
    return {"url": url, "source_platform": source_platform, "snippet": snippet}


# ---------------------------------------------------------------------------
# Source 1 — Google Custom Search API
# ---------------------------------------------------------------------------

def _search_google_api(query: str, num_results: int) -> list[SearchResult]:
    if not config.GOOGLE_API_KEY or not config.GOOGLE_CSE_ID:
        return []

    results: list[SearchResult] = []
    start = 1
    platform = "Google Custom Search"

    while len(results) < num_results:
        batch = min(10, num_results - len(results))  # API max is 10 per call
        params = {
            "key": config.GOOGLE_API_KEY,
            "cx":  config.GOOGLE_CSE_ID,
            "q":   query,
            "num": batch,
            "start": start,
        }
        try:
            resp = requests.get(
                "https://www.googleapis.com/customsearch/v1",
                params=params,
                timeout=config.REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning(f"Google CSE API error: {exc}")
            break

        items = data.get("items", [])
        if not items:
            break

        for item in items:
            url = item.get("link", "")
            snippet = item.get("snippet", "")
            if url and not _is_blacklisted(url):
                results.append(_make_result(url, platform, snippet))

        start += batch
        if start > 91:  # Google CSE max start index is 91 (pages 1–10)
            break

    logger.info(f"Google CSE: {len(results)} results for {query!r}")
    return results[:num_results]


# ---------------------------------------------------------------------------
# Source 2 — Bing Search API
# ---------------------------------------------------------------------------

def _search_bing_api(query: str, num_results: int) -> list[SearchResult]:
    if not config.BING_API_KEY:
        return []

    results: list[SearchResult] = []
    offset = 0
    platform = "Bing Search API"

    while len(results) < num_results:
        count = min(50, num_results - len(results))  # Bing API max 50 per call
        params = {"q": query, "count": count, "offset": offset, "mkt": "en-US"}
        headers = {"Ocp-Apim-Subscription-Key": config.BING_API_KEY}

        try:
            resp = requests.get(
                "https://api.bing.microsoft.com/v7.0/search",
                params=params,
                headers=headers,
                timeout=config.REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning(f"Bing API error: {exc}")
            break

        web_pages = data.get("webPages", {}).get("value", [])
        if not web_pages:
            break

        for page in web_pages:
            url = page.get("url", "")
            snippet = page.get("snippet", "")
            if url and not _is_blacklisted(url):
                results.append(_make_result(url, platform, snippet))

        offset += count
        if len(web_pages) < count:
            break

    logger.info(f"Bing API: {len(results)} results for {query!r}")
    return results[:num_results]


# ---------------------------------------------------------------------------
# Source 3 — googlesearch-python library (no API key)
# ---------------------------------------------------------------------------

def _search_google_library(query: str, num_results: int) -> list[SearchResult]:
    time.sleep(random.uniform(2, 5))
    platform = "Google"
    try:
        from googlesearch import search as gsearch
        urls = [
            url for url in gsearch(query, num_results=num_results, lang="en", sleep_interval=2)
            if url and not _is_blacklisted(url)
        ]
        results = [_make_result(url, platform) for url in urls]
        logger.info(f"Google library: {len(results)} results for {query!r}")
        return results
    except Exception as exc:
        logger.warning(f"Google library search failed: {exc}")
        return []


# ---------------------------------------------------------------------------
# Source 4 — Bing HTML scraping (no API key)
# ---------------------------------------------------------------------------

def _search_bing_html(query: str, num_results: int) -> list[SearchResult]:
    time.sleep(random.uniform(2, 4))
    platform = "Bing"
    headers = {"User-Agent": random.choice(config.USER_AGENTS)}
    encoded = urllib.parse.quote_plus(query)
    search_url = (
        f"https://www.bing.com/search?q={encoded}"
        f"&count={num_results}&setlang=en"
    )

    try:
        resp = requests.get(
            search_url, headers=headers, timeout=config.REQUEST_TIMEOUT
        )
        resp.raise_for_status()
    except Exception as exc:
        logger.warning(f"Bing HTML search failed: {exc}")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[SearchResult] = []

    for block in soup.select("li.b_algo"):
        a = block.select_one("h2 a")
        if not a:
            continue
        href = a.get("href", "")

        # Decode Bing redirect wrapper (u=a1<base64url>)
        parsed_href = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed_href.query)
        if "u" in qs:
            raw = qs["u"][0]
            if raw.startswith("a1"):
                raw = raw[2:]
            try:
                href = base64.urlsafe_b64decode(raw + "==").decode("utf-8", errors="ignore")
            except Exception:
                pass

        snippet_tag = block.select_one("p")
        snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

        if href.startswith("http") and not _is_blacklisted(href):
            results.append(_make_result(href, platform, snippet))

        if len(results) >= num_results:
            break

    logger.info(f"Bing HTML: {len(results)} results for {query!r}")
    return results


# ---------------------------------------------------------------------------
# URL deduplication
# ---------------------------------------------------------------------------

_TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "source", "fbclid", "gclid", "mc_cid", "mc_eid",
})


def _normalize_url(url: str) -> str:
    try:
        p = urllib.parse.urlparse(url)
        scheme = p.scheme.lower()
        netloc = p.netloc.lower()
        path = p.path.rstrip("/")
        qs = urllib.parse.parse_qs(p.query, keep_blank_values=True)
        clean_qs = {k: v for k, v in qs.items() if k.lower() not in _TRACKING_PARAMS}
        query = urllib.parse.urlencode(clean_qs, doseq=True)
        return urllib.parse.urlunparse((scheme, netloc, path, "", query, ""))
    except Exception:
        return url


def _normalize_domain(url: str) -> str:
    try:
        return urllib.parse.urlparse(url.lower()).netloc.lstrip("www.")
    except Exception:
        return url


def deduplicate_results(results: list[SearchResult]) -> list[SearchResult]:
    """
    Deduplicate by normalized URL first, then by domain.
    Keeps the first occurrence of each unique URL / domain.
    """
    seen_urls: set[str] = set()
    seen_domains: set[str] = set()
    unique: list[SearchResult] = []

    for r in results:
        url = r["url"]
        norm_url = _normalize_url(url)
        norm_domain = _normalize_domain(url)

        if norm_url in seen_urls:
            continue
        # Allow multiple LinkedIn company pages (different companies, same domain)
        if norm_domain in seen_domains and not _is_linkedin_company(url):
            continue

        seen_urls.add(norm_url)
        seen_domains.add(norm_domain)
        unique.append(r)

    return unique


def deduplicate_urls(urls: list[str]) -> list[str]:
    """Convenience wrapper — deduplicates a plain list of URL strings."""
    results = [{"url": u, "source_platform": "", "snippet": ""} for u in urls]
    return [r["url"] for r in deduplicate_results(results)]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_search_results(
    query: str,
    num_results: int = 10,
) -> list[SearchResult]:
    """
    Execute a single query and return up to num_results deduplicated results.

    Priority cascade:
      1. Google Custom Search API (if GOOGLE_API_KEY + GOOGLE_CSE_ID set)
      2. Bing Search API          (if BING_API_KEY set)
      3. googlesearch-python      (library installed, no key required)
      4. Bing HTML scraping       (no key required)

    LinkedIn company page URLs found in any results are passed through
    with source_platform='LinkedIn' and must NOT be scraped — they are
    stored as linkedin_company_url in the lead record only.
    """
    results: list[SearchResult] = []

    # Source 1 — Google CSE API
    if config.GOOGLE_API_KEY and config.GOOGLE_CSE_ID:
        results = _search_google_api(query, num_results)
        if len(results) >= 3:
            return results[:num_results]

    # Source 2 — Bing Search API
    if config.BING_API_KEY:
        bing_api = _search_bing_api(query, num_results)
        seen = {r["url"] for r in results}
        results += [r for r in bing_api if r["url"] not in seen]
        if len(results) >= 3:
            return results[:num_results]

    # Source 3 — googlesearch-python
    try:
        lib_results = _search_google_library(query, num_results)
        seen = {r["url"] for r in results}
        results += [r for r in lib_results if r["url"] not in seen]
        if len(results) >= 3:
            return results[:num_results]
    except Exception:
        pass

    # Source 4 — Bing HTML scraping
    bing_html = _search_bing_html(query, num_results)
    seen = {r["url"] for r in results}
    results += [r for r in bing_html if r["url"] not in seen]

    return results[:num_results]


def get_seed_results() -> list[SearchResult]:
    """Return seed URLs from config as search results with source_platform='Seed URL'."""
    return [
        {"url": url, "source_platform": "Seed URL", "snippet": ""}
        for url in config.SEED_URLS
        if url and not _is_blacklisted(url)
    ]
