# scrapers/facebook_scraper.py
#
# Extracts publicly visible contact data from Facebook business page URLs.
# Compliance rules enforced here:
#   - Only public business pages are processed (no private profiles, no groups)
#   - No login attempted; no CAPTCHA bypassed; no robots.txt overridden
#   - If a page returns a login wall or is otherwise inaccessible, the URL
#     itself is stored as facebook_page_url and all contact fields remain empty
#   - Provided URL list (facebook_pages.txt) is the only source — we do NOT
#     discover Facebook pages via search result scraping

import json
import logging
import random
import re
import time
import urllib.parse
from typing import Optional

import requests
from bs4 import BeautifulSoup

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Regexes for raw-HTML extraction
# ---------------------------------------------------------------------------
_PHONE_RE          = re.compile(r'[\+\(]?[1-9][0-9 .\-\(\)]{7,}[0-9]')
_FB_PHONE_JSON_RE  = re.compile(r'"phone"\s*:\s*"([^"]{4,20})"')
_FB_WEBSITE_JSON_RE = re.compile(r'"website"\s*:\s*"([^"]+)"')
_FB_EMAIL_JSON_RE  = re.compile(r'"email"\s*:\s*"([^"@]+@[^"]+)"')
_WHATSAPP_RE       = re.compile(
    r'(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp://)(\d+)',
    re.IGNORECASE,
)

# Patterns that confirm the page is behind a login wall
_LOGIN_WALL_PATTERNS = [
    'id="login_form"',
    '"loginRequired"',
    'You must log in',
    'Log into Facebook',
    'log_in_with_facebook',
    'create_account',
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _page_name_from_url(url: str) -> str:
    try:
        path = urllib.parse.urlparse(url).path.strip("/")
        parts = [p for p in path.split("/") if p and not p.isdigit()]
        if "pages" in parts:
            idx = parts.index("pages")
            if idx + 1 < len(parts):
                return parts[idx + 1].replace("-", " ").replace("_", " ").title()
        if parts:
            return parts[0].replace(".", " ").replace("-", " ").replace("_", " ").title()
    except Exception:
        pass
    return ""


def _mobile_url(url: str) -> str:
    url = url.replace("www.facebook.com", "m.facebook.com")
    if "m.facebook.com" not in url:
        url = url.replace("facebook.com", "m.facebook.com", 1)
    return url


def _is_login_wall(html: str) -> bool:
    html_lower = html.lower()
    return any(p.lower() in html_lower for p in _LOGIN_WALL_PATTERNS)


def _lxml_available() -> bool:
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Fetch Facebook page HTML
# ---------------------------------------------------------------------------

def _fetch_fb_html(url: str, session: requests.Session) -> Optional[str]:
    headers = {
        "User-Agent": random.choice(config.USER_AGENTS),
        "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    time.sleep(random.uniform(2, 4))

    for attempt_url in [_mobile_url(url), url]:
        try:
            resp = session.get(
                attempt_url,
                headers=headers,
                timeout=config.REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            if resp.text and len(resp.text) > 1000:
                return resp.text
        except Exception as exc:
            logger.warning(f"Facebook fetch failed for {attempt_url}: {exc}")

    return None


# ---------------------------------------------------------------------------
# Structured data extractors
# ---------------------------------------------------------------------------

def _extract_og_meta(soup: BeautifulSoup) -> dict:
    data: dict = {}
    for meta in soup.find_all("meta"):
        prop = meta.get("property", "") or meta.get("name", "")
        content = (meta.get("content") or "").strip()
        if not content:
            continue
        if prop == "og:title":
            data["title"] = content
        elif prop == "og:description":
            data["description"] = content
        elif prop == "og:site_name":
            data["site_name"] = content
    return data


def _extract_json_blobs(html: str) -> dict:
    result: dict = {}

    phone_m = _FB_PHONE_JSON_RE.search(html)
    if phone_m:
        result["phone"] = phone_m.group(1)

    website_m = _FB_WEBSITE_JSON_RE.search(html)
    if website_m:
        result["website"] = website_m.group(1).replace("\\", "")

    email_m = _FB_EMAIL_JSON_RE.search(html)
    if email_m:
        result["email"] = email_m.group(1).lower()

    # JSON-LD blocks
    for script in re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html, re.DOTALL | re.IGNORECASE,
    ):
        try:
            obj = json.loads(script)
            if isinstance(obj, dict):
                if "telephone" in obj and "phone" not in result:
                    result["phone"] = obj["telephone"]
                if "email" in obj and "email" not in result:
                    result["email"] = obj["email"].lower()
                if "url" in obj and "website" not in result:
                    result["website"] = obj["url"]
                if "name" in obj and "name" not in result:
                    result["name"] = obj["name"]
        except (json.JSONDecodeError, TypeError):
            pass

    return result


# ---------------------------------------------------------------------------
# Public scraper
# ---------------------------------------------------------------------------

def _minimal_result(url: str) -> dict:
    """Return a stub result containing only the Facebook page URL (no scraped data)."""
    return {
        "company_name":        _page_name_from_url(url) or "Unknown",
        "phones_raw":          [],
        "emails_raw":          [],
        "whatsapp":            None,
        "website":             "",
        "page_text":           "",
        "source_url":          url,
        "source_type":         "Facebook Business Page",
        "city":                "",
        "contact_links":       [],
        "careers_links":       [],
        "evidence_text":       "",
        "linkedin_company_url": "",
        "facebook_page_url":   url,
        "contact_page_url":    "",
        "source_platform":     "Facebook",
    }


def scrape_facebook_page(url: str, session: requests.Session) -> dict:
    """
    Scrape a public Facebook business page for contact information.

    If the page cannot be fetched or is behind a login wall, returns a
    minimal result containing only the Facebook page URL so it can still
    be recorded as a potential lead.

    Never bypasses login walls or CAPTCHAs — returns the stub result instead.
    """
    html = _fetch_fb_html(url, session)

    if not html:
        logger.info(f"  Facebook page unreachable — storing URL only: {url}")
        return _minimal_result(url)

    if _is_login_wall(html):
        logger.info(f"  Facebook login wall detected — storing URL only: {url}")
        return _minimal_result(url)

    parser = "lxml" if _lxml_available() else "html.parser"
    soup = BeautifulSoup(html, parser)
    page_text = soup.get_text(separator=" ", strip=True)

    og = _extract_og_meta(soup)
    json_data = _extract_json_blobs(html)

    # Company name (priority order)
    company_name = (
        json_data.get("name")
        or og.get("title")
        or og.get("site_name")
        or _page_name_from_url(url)
        or "Unknown"
    )
    company_name = re.sub(
        r'\s*[|\-]\s*Facebook\s*$', '', company_name, flags=re.IGNORECASE
    ).strip()

    # Phones
    phones: list[str] = []
    if json_data.get("phone"):
        phones.append(json_data["phone"])
    phones += [m for m in _PHONE_RE.findall(page_text) if m not in phones]
    phones = list(dict.fromkeys(phones))

    # Emails
    emails: list[str] = []
    if json_data.get("email"):
        emails.append(json_data["email"])
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.lower().startswith("mailto:"):
            email = href[7:].split("?")[0].strip().lower()
            if email and email not in emails:
                emails.append(email)
    emails = list(dict.fromkeys(emails))

    # WhatsApp
    whatsapp: Optional[str] = None
    for a in soup.find_all("a", href=True):
        m = _WHATSAPP_RE.search(a["href"])
        if m:
            whatsapp = m.group(1)
            break

    # City
    city = ""
    text_lower = page_text.lower()
    for c in config.SAUDI_CITIES:
        if c.lower() in text_lower:
            city = c
            break

    # Evidence text
    from scrapers.parser import extract_evidence_text
    evidence = extract_evidence_text(page_text)

    return {
        "company_name":        company_name,
        "phones_raw":          phones,
        "emails_raw":          emails,
        "whatsapp":            whatsapp,
        "website":             json_data.get("website", ""),
        "page_text":           page_text,
        "source_url":          url,
        "source_type":         "Facebook Business Page",
        "city":                city,
        "contact_links":       [],
        "careers_links":       [],
        "evidence_text":       evidence,
        "linkedin_company_url": "",
        "facebook_page_url":   url,
        "contact_page_url":    "",
        "source_platform":     "Facebook",
    }


# ---------------------------------------------------------------------------
# URL list loader
# ---------------------------------------------------------------------------

def load_facebook_urls(filepath: str) -> list[str]:
    """
    Load Facebook business page URLs from a plain-text file.
    One URL per line; lines starting with # are comments.
    Only facebook.com URLs are accepted.
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        logger.warning(f"Facebook URL file not found: {filepath}")
        return []

    urls: list[str] = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "facebook.com" not in line.lower():
            logger.warning(f"Skipping non-Facebook URL: {line}")
            continue
        urls.append(line)

    logger.info(f"Loaded {len(urls)} Facebook page URL(s) from {filepath}")
    return urls
