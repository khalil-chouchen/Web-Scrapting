# scrapers/parser.py
# Pure-HTML extraction: no network calls.
# Extracts: contact info, social links, decision-maker, careers page,
#           evidence_text, Saudi city — all tuned for the education sector.

import json
import re
import logging
import urllib.parse

import tldextract
import phonenumbers

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Compiled regexes
# ---------------------------------------------------------------------------

_PHONE_RE = re.compile(r'[\+\(]?[1-9][0-9 .\-\(\)]{7,}[0-9]')

_EMAIL_RE = re.compile(
    r"(?<![a-zA-Z0-9._%+\-])"
    r"[a-zA-Z0-9._%+\-]{1,64}"
    r"@"
    r"[a-zA-Z0-9.\-]{1,253}"
    r"\.[a-zA-Z]{2,}"
    r"(?![a-zA-Z0-9._%+\-])"
)

_WHATSAPP_RE = re.compile(
    r'(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp://)(\d+)',
    re.IGNORECASE,
)

_CONTACT_KW  = {"contact", "about", "reach", "get-in-touch", "getintouch"}
_CAREERS_KW  = {
    "career", "careers", "job", "jobs", "vacancy", "vacancies",
    "recruitment", "hiring", "faculty", "teach", "work-with-us",
    "join-us", "joinUs", "openings", "positions",
}
_GENERIC_TITLE = {
    "home", "contact", "about", "us", "welcome", "index",
    "main", "page", "site", "official", "website",
}

# Keywords that trigger evidence_text extraction (education sector)
_EVIDENCE_KW: list[str] = [
    "university", "college", "school", "education", "academic", "faculty",
    "professor", "teacher", "lecturer", "dean", "principal", "instructor",
    "curriculum", "campus", "student", "admission", "enrollment",
    "training center", "vocational", "e-learning", "distance learning",
    "international school", "language center", "recruitment",
    # Arabic
    "جامعة", "مدرسة", "كلية", "تعليم", "معلم", "أكاديمي", "طالب",
    "مركز تدريب", "توظيف",
]

# Decision-maker role keywords (ordered: most senior first)
_DECISION_MAKER_ROLES: list[str] = [
    "president", "vice president", "chancellor", "vice chancellor",
    "dean", "associate dean", "assistant dean",
    "principal", "vice principal",
    "academic director", "director of education", "executive director",
    "hr manager", "hr director", "human resources manager", "human resources director",
    "recruitment manager", "talent acquisition manager",
    "faculty affairs", "faculty manager",
    "training manager", "education coordinator",
    "school owner", "school director",
]

# Name-like pattern: 2–3 capitalized words (handles "Dr. Firstname Lastname")
_NAME_RE = re.compile(
    r'(?:Dr\.?|Prof\.?|Mr\.?|Mrs\.?|Ms\.?)?\s*'
    r'([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){1,2})',
)


# ---------------------------------------------------------------------------
# Company name extraction helpers
# ---------------------------------------------------------------------------

def _extract_schema_org_name(soup) -> str:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            raw = script.string or ""
            data = json.loads(raw)
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    continue
                schema_type = item.get("@type", "")
                if isinstance(schema_type, list):
                    schema_type = " ".join(schema_type)
                org_types = {
                    "Organization", "LocalBusiness", "EducationalOrganization",
                    "CollegeOrUniversity", "School", "HighSchool",
                }
                if any(t in schema_type for t in org_types):
                    name = str(item.get("name", "")).strip()
                    if name:
                        return name
        except (json.JSONDecodeError, AttributeError, TypeError):
            continue
    return ""


def _extract_footer_name(soup) -> str:
    footer = soup.find("footer")
    if not footer:
        return ""
    text = footer.get_text(separator=" ", strip=True)
    m = re.search(
        r'(?:©|\bCopyright\b)\s*\d{4}\s+([A-Za-z][^\.\n]{2,80})',
        text, re.IGNORECASE,
    )
    if m:
        candidate = m.group(1).strip().rstrip(".")
        if 3 < len(candidate) < 100:
            return candidate
    return ""


def extract_company_name(soup, url: str) -> str:
    schema = _extract_schema_org_name(soup)
    if schema:
        return schema

    og = soup.find("meta", property="og:site_name")
    if og and og.get("content", "").strip():
        return og["content"].strip()

    title_tag = soup.find("title")
    if title_tag and title_tag.string:
        segments = re.split(r'\s*[|\-–—]\s*', title_tag.string.strip())
        candidates = [
            s.strip() for s in segments
            if len(s.strip()) > 3 and s.strip().lower() not in _GENERIC_TITLE
        ]
        if candidates:
            return max(candidates, key=len)

    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(strip=True)[:100]

    footer_name = _extract_footer_name(soup)
    if footer_name:
        return footer_name

    ext = tldextract.extract(url)
    if ext.domain:
        return ext.domain.replace("-", " ").title()

    return "Unknown"


# ---------------------------------------------------------------------------
# Decision-maker extraction
# ---------------------------------------------------------------------------

def extract_decision_maker(soup, page_text: str) -> tuple[str, str]:
    """
    Extract the name and role of the primary decision-maker visible on the page.

    Priority:
    1. schema.org Person / Employee JSON-LD block
    2. Regex scan near role keywords in page text

    Returns (name, role) — both empty strings if nothing found.
    """
    # 1. schema.org
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            raw = script.string or ""
            data = json.loads(raw)
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    continue
                schema_type = item.get("@type", "")
                if "Person" in schema_type or "Employee" in schema_type:
                    name = str(item.get("name", "")).strip()
                    role = str(item.get("jobTitle", "")).strip()
                    if name:
                        return name, role
        except (json.JSONDecodeError, AttributeError, TypeError):
            continue

    # 2. Regex scan: "Role: Name" or "Role - Name" or "Name, Role"
    for role_kw in _DECISION_MAKER_ROLES:
        pattern = (
            rf'\b{re.escape(role_kw)}\b'
            r'[\s:,\-]{1,5}'
            r'(?:Dr\.?|Prof\.?|Mr\.?|Mrs\.?|Ms\.?)?\s*'
            r'([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){1,2})'
        )
        m = re.search(pattern, page_text, re.IGNORECASE)
        if m:
            name = m.group(1).strip()
            if 4 < len(name) < 60:
                return name, role_kw.title()

    return "", ""


# ---------------------------------------------------------------------------
# Phone, email, WhatsApp extraction
# ---------------------------------------------------------------------------

def extract_phones(soup) -> list[str]:
    text = soup.get_text(separator=" ")
    seen: set[str] = set()
    valid: list[str] = []
    for raw in _PHONE_RE.findall(text):
        raw = raw.strip()
        if raw in seen:
            continue
        try:
            parsed = phonenumbers.parse(raw, "SA")
            if phonenumbers.is_valid_number(parsed):
                seen.add(raw)
                valid.append(raw)
        except phonenumbers.phonenumberutil.NumberParseException:
            pass
    return valid


def extract_emails(soup) -> list[str]:
    seen: set[str] = set()
    emails: list[str] = []

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.lower().startswith("mailto:"):
            email = href[7:].split("?")[0].strip().lower()
            if email and email not in seen:
                seen.add(email)
                emails.append(email)

    for m in _EMAIL_RE.finditer(soup.get_text(separator=" ")):
        email = m.group(0).lower()
        if email not in seen:
            seen.add(email)
            emails.append(email)

    return emails


def extract_whatsapp(soup) -> str | None:
    for a in soup.find_all("a", href=True):
        m = _WHATSAPP_RE.search(a["href"])
        if m:
            return m.group(1)
    m = _WHATSAPP_RE.search(soup.get_text(separator=" "))
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Internal link extraction
# ---------------------------------------------------------------------------

def _link_matches(tag, keywords: set[str]) -> bool:
    combined = (tag.get("href", "") + " " + tag.get_text(separator=" ")).lower()
    return any(kw in combined for kw in keywords)


def _abs_same_domain(tag_href: str, base_url: str) -> str | None:
    full = urllib.parse.urljoin(base_url, tag_href)
    base_netloc = urllib.parse.urlparse(base_url).netloc.lower()
    full_netloc = urllib.parse.urlparse(full).netloc.lower()
    if full.startswith("http") and full_netloc == base_netloc:
        return full
    return None


def extract_contact_links(soup, base_url: str) -> list[str]:
    seen: set[str] = set()
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        if _link_matches(a, _CONTACT_KW):
            abs_url = _abs_same_domain(a["href"], base_url)
            if abs_url and abs_url not in seen:
                seen.add(abs_url)
                links.append(abs_url)
    return links[:3]


def extract_careers_links(soup, base_url: str) -> list[str]:
    seen: set[str] = set()
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        if _link_matches(a, _CAREERS_KW):
            abs_url = _abs_same_domain(a["href"], base_url)
            if abs_url and abs_url not in seen:
                seen.add(abs_url)
                links.append(abs_url)
    return links[:3]


# ---------------------------------------------------------------------------
# Social media link extraction
# ---------------------------------------------------------------------------

def extract_social_links(soup, base_url: str) -> dict[str, str]:
    linkedin_url = ""
    facebook_url = ""

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        href_lower = href.lower()

        if not linkedin_url and "linkedin.com/company/" in href_lower:
            if href.startswith("http"):
                linkedin_url = href
            elif href.startswith("//"):
                linkedin_url = "https:" + href

        if not facebook_url and "facebook.com/" in href_lower:
            parsed_fb = urllib.parse.urlparse(href)
            path = parsed_fb.path.strip("/")
            if path and path not in ("", "login", "sharer"):
                if href.startswith("http"):
                    facebook_url = href
                elif href.startswith("//"):
                    facebook_url = "https:" + href

    return {"linkedin_company_url": linkedin_url, "facebook_page_url": facebook_url}


# ---------------------------------------------------------------------------
# Evidence text extraction
# ---------------------------------------------------------------------------

def extract_evidence_text(page_text: str) -> str:
    """
    Return the first sentence (up to 300 chars) containing an education keyword.
    Used to justify why a page was flagged as an education sector lead.
    """
    sentences = re.split(r'(?<=[.!?\n])\s+', page_text)
    for sentence in sentences:
        sent_lower = sentence.lower()
        if any(kw in sent_lower for kw in _EVIDENCE_KW):
            snippet = sentence.strip()
            if len(snippet) > 20:
                return snippet[:300]
    return ""


# ---------------------------------------------------------------------------
# City and source-type extraction
# ---------------------------------------------------------------------------

def extract_saudi_city(page_text: str) -> str:
    text_lower = page_text.lower()
    for city in config.SAUDI_CITIES:
        if city.lower() in text_lower:
            return city
    return ""


def infer_source_type(url: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    if any(kw in path for kw in ("career", "job", "recruitment", "hiring", "vacancy", "faculty")):
        return "Careers Page"
    if any(kw in path for kw in ("contact", "reach", "get-in-touch")):
        return "Contact Page"
    if "about" in path:
        return "About Page"
    return "Official Website"


# ---------------------------------------------------------------------------
# Main parse orchestrator
# ---------------------------------------------------------------------------

def parse_page(soup, url: str) -> dict:
    """
    Orchestrate all extraction functions for one page.

    Returns a dict with keys:
      company_name, phones_raw, emails_raw, whatsapp, contact_links,
      careers_links, page_text, city, source_type, evidence_text,
      linkedin_company_url, facebook_page_url, contact_page_url,
      careers_page_url, decision_maker_name, decision_maker_role,
      source_platform (empty — caller sets this)
    """
    page_text = soup.get_text(separator=" ", strip=True)
    contact_links = extract_contact_links(soup, url)
    careers_links = extract_careers_links(soup, url)
    social = extract_social_links(soup, url)
    dm_name, dm_role = extract_decision_maker(soup, page_text)

    return {
        "company_name":          extract_company_name(soup, url),
        "phones_raw":            extract_phones(soup),
        "emails_raw":            extract_emails(soup),
        "whatsapp":              extract_whatsapp(soup),
        "contact_links":         contact_links,
        "careers_links":         careers_links,
        "page_text":             page_text,
        "city":                  extract_saudi_city(page_text),
        "source_type":           infer_source_type(url),
        "evidence_text":         extract_evidence_text(page_text),
        "linkedin_company_url":  social["linkedin_company_url"],
        "facebook_page_url":     social["facebook_page_url"],
        "contact_page_url":      contact_links[0] if contact_links else "",
        "careers_page_url":      careers_links[0] if careers_links else "",
        "decision_maker_name":   dm_name,
        "decision_maker_role":   dm_role,
        "source_platform":       "",   # set by caller
    }


def merge_parsed(base: dict, extra: dict) -> dict:
    """Merge a sub-page parse result into the base page result."""
    seen_phones = set(base["phones_raw"])
    for p in extra["phones_raw"]:
        if p not in seen_phones:
            base["phones_raw"].append(p)
            seen_phones.add(p)

    seen_emails = set(base["emails_raw"])
    for e in extra["emails_raw"]:
        if e not in seen_emails:
            base["emails_raw"].append(e)
            seen_emails.add(e)

    for field in ("whatsapp", "city", "linkedin_company_url", "facebook_page_url",
                  "contact_page_url", "careers_page_url", "evidence_text",
                  "decision_maker_name", "decision_maker_role"):
        if not base.get(field) and extra.get(field):
            base[field] = extra[field]

    base["page_text"] += " " + extra["page_text"]
    return base
