# scrapers/website_scraper.py
# Fetches web pages with:
#   - robots.txt compliance (cached per domain)
#   - rotating user agents
#   - retry with per-attempt rate-limit sleep
#   - same-domain guard on sub-page links
#   - graceful error handling per HTTP status class

import time
import random
import logging
import urllib.parse
import urllib.robotparser

import requests
from bs4 import BeautifulSoup

import config

logger = logging.getLogger(__name__)

try:
    import lxml  # noqa: F401
    _BS_PARSER = "lxml"
except ImportError:
    _BS_PARSER = "html.parser"

try:
    import tldextract as _tldextract
    _TLDEXTRACT_OK = True
except ImportError:
    _TLDEXTRACT_OK = False

# Per-domain robots.txt cache (RobotFileParser or None)
_robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_ua_instance = None


# ---------------------------------------------------------------------------
# User-Agent helpers
# ---------------------------------------------------------------------------

def _get_ua_instance():
    global _ua_instance
    if _ua_instance is None:
        try:
            from fake_useragent import UserAgent
            _ua_instance = UserAgent()
        except Exception:
            _ua_instance = False
    return _ua_instance


def get_user_agent() -> str:
    ua = _get_ua_instance()
    if ua:
        try:
            return ua.random
        except Exception:
            pass
    return random.choice(config.USER_AGENTS)


# ---------------------------------------------------------------------------
# robots.txt compliance
# ---------------------------------------------------------------------------

def _domain_root(url: str) -> str:
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def _fetch_robots_txt(domain_root: str) -> urllib.robotparser.RobotFileParser | None:
    robots_url = domain_root.rstrip("/") + "/robots.txt"
    try:
        resp = requests.get(
            robots_url,
            headers={"User-Agent": get_user_agent()},
            timeout=5,
        )
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(robots_url)
        rp.feed(resp.text)
        return rp
    except Exception as exc:
        logger.debug(f"robots.txt unavailable for {domain_root}: {exc}")
        return None


def is_allowed_by_robots(url: str) -> bool:
    root = _domain_root(url)
    if root not in _robots_cache:
        _robots_cache[root] = _fetch_robots_txt(root)
    rp = _robots_cache[root]
    if rp is None:
        return True  # unreachable robots.txt → allow
    try:
        return rp.can_fetch("*", url)
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Same-domain guard
# ---------------------------------------------------------------------------

def _same_domain(base_url: str, candidate_url: str) -> bool:
    """True when both URLs share the same registerable domain."""
    if _TLDEXTRACT_OK:
        try:
            e1 = _tldextract.extract(base_url)
            e2 = _tldextract.extract(candidate_url)
            return e1.domain == e2.domain and e1.suffix == e2.suffix
        except Exception:
            pass
    # Fallback: compare netloc (less precise but always available)
    h1 = urllib.parse.urlparse(base_url).netloc.lstrip("www.")
    h2 = urllib.parse.urlparse(candidate_url).netloc.lstrip("www.")
    return h1 == h2


# ---------------------------------------------------------------------------
# Page fetcher with retry + rate limiting
# ---------------------------------------------------------------------------

def fetch_page(
    url: str,
    session: requests.Session,
    retries: int = config.REQUEST_RETRIES,
) -> BeautifulSoup | None:
    """
    Fetch a single URL and return a BeautifulSoup tree.

    - Checks robots.txt before any request.
    - Retries on connection errors and 5xx responses.
    - Does NOT retry 4xx client errors (404, 403, 410, etc.).
    - Always sleeps RATE_LIMIT_SECONDS between attempts (polite crawling).
    """
    if not is_allowed_by_robots(url):
        logger.warning(f"robots.txt disallows: {url}")
        return None

    for attempt in range(1, retries + 1):
        try:
            resp = session.get(
                url,
                headers={"User-Agent": get_user_agent()},
                timeout=config.REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, _BS_PARSER)
            return soup

        except requests.exceptions.HTTPError as exc:
            code = exc.response.status_code
            logger.warning(f"HTTP {code} on {url}")
            if 400 <= code < 500:
                break  # Client errors — no point retrying

        except requests.exceptions.Timeout:
            logger.warning(f"Timeout (attempt {attempt}/{retries}): {url}")

        except requests.exceptions.ConnectionError:
            logger.warning(f"Connection error (attempt {attempt}/{retries}): {url}")

        except requests.exceptions.TooManyRedirects:
            logger.warning(f"Too many redirects: {url}")
            break

        except Exception as exc:
            logger.warning(f"Unexpected error on {url}: {exc}")
            break

        finally:
            time.sleep(config.RATE_LIMIT_SECONDS)

    return None


# ---------------------------------------------------------------------------
# Sub-page crawler (contact / about / careers)
# ---------------------------------------------------------------------------

def fetch_contact_subpages(
    base_url: str,
    session: requests.Session,
    contact_links: list[str],
    max_pages: int = config.MAX_PAGES_PER_DOMAIN,
) -> list[BeautifulSoup]:
    """
    Fetch up to max_pages contact/about sub-pages.
    Enforces same-domain constraint to avoid cross-domain traversal.
    """
    soups: list[BeautifulSoup] = []
    for link in contact_links:
        if len(soups) >= max_pages:
            break
        if not _same_domain(base_url, link):
            logger.debug(f"Skipping cross-domain sub-page: {link}")
            continue
        soup = fetch_page(link, session)
        if soup is not None:
            soups.append(soup)
    return soups
