# utils/lead_filter.py
# Saudi education lead acceptance gate.
# Every candidate must pass ALL checks before being written to the accepted CSV.

import urllib.parse
import logging

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_ARTICLE_PATTERNS = (
    "/article/", "/articles/", "/blog/", "/blogs/",
    "/news/", "/guide/", "/guides/", "/report/", "/reports/",
    "/practice-policy/", "/encyclopedia/", "/wiki/", "/press-release/",
)

_GENERIC_NAME_FRAGMENTS: frozenset[str] = frozenset({
    "wikipedia", "blog", "news", "article", "report", "guide",
    "association", "government", "gov", "ministry", "department of",
    "journal",
})

_UNACCEPTABLE_TYPES: frozenset[str] = frozenset({"Rejected", "Unknown"})

# Education relevance keywords for the explicit gate
_EDUCATION_RELEVANCE_KW: frozenset[str] = frozenset({
    "university", "college", "school", "education", "academic", "faculty",
    "professor", "teacher", "lecturer", "instructor", "dean", "principal",
    "curriculum", "campus", "training", "vocational", "e-learning",
    "language center", "international school",
    # Arabic
    "جامعة", "مدرسة", "كلية", "تعليم", "معلم", "أكاديمي", "مركز تدريب",
})


# ---------------------------------------------------------------------------
# Internal checks
# ---------------------------------------------------------------------------

def _has_saudi_signal(parsed: dict, phone_info: dict | None, url: str) -> bool:
    if phone_info and phone_info.get("international", "").startswith("+966"):
        return True
    combined = " ".join([
        parsed.get("page_text", ""),
        url,
        parsed.get("company_name", ""),
    ]).lower()
    return any(kw in combined for kw in config.SAUDI_LOCATION_KEYWORDS)


def _has_contact_method(parsed: dict, phone_info: dict | None, email: str) -> bool:
    return bool(
        email
        or phone_info
        or parsed.get("whatsapp")
        or parsed.get("contact_page_url")
        or parsed.get("careers_page_url")
        or parsed.get("linkedin_company_url")
        or parsed.get("facebook_page_url")
    )


def _is_education_relevant(parsed: dict, url: str) -> bool:
    combined = (parsed.get("page_text", "") + " " + url).lower()
    return any(kw in combined for kw in _EDUCATION_RELEVANCE_KW)


def _url_is_article(url: str) -> bool:
    path = urllib.parse.urlparse(url.lower()).path
    return any(p in path for p in _ARTICLE_PATTERNS)


def _domain_is_blacklisted(url: str) -> bool:
    host = urllib.parse.urlparse(url.lower()).netloc.lstrip("www.")
    return any(host == bl or host.endswith("." + bl) for bl in config.BLACKLISTED_DOMAINS)


def _name_is_generic(name: str) -> bool:
    name_lower = name.lower()
    return any(frag in name_lower for frag in _GENERIC_NAME_FRAGMENTS)


def _is_saudi_phone(phone_info: dict | None) -> bool:
    return bool(phone_info and phone_info.get("international", "").startswith("+966"))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_saudi_relevant_lead(
    parsed: dict,
    phone_info: dict | None,
    email: str,
    url: str,
    lead_score: int,
    min_score: int,
    category: str,
    quality_mode: str = "balanced",
) -> tuple[bool, str]:
    """
    Decide whether an education lead should be accepted.

    Returns (accepted: bool, reason: str).
    """

    # --- Hard rejections ---

    if _domain_is_blacklisted(url):
        netloc = urllib.parse.urlparse(url).netloc
        return False, f"Blacklisted domain: {netloc}"

    if _url_is_article(url):
        return False, "URL is an article/blog/news page, not an institution page"

    if category == "Rejected":
        return False, "Negative keywords detected (unrelated industry)"

    if not _is_education_relevant(parsed, url):
        return False, "Page contains no education or academic relevance keywords"

    if not _has_contact_method(parsed, phone_info, email):
        return False, (
            "No contact information found: "
            "no email, phone, WhatsApp, contact page, careers page, LinkedIn, or Facebook"
        )

    if lead_score < min_score:
        return False, f"Confidence score {lead_score} is below threshold {min_score}"

    company = parsed.get("company_name", "")
    if _name_is_generic(company) and lead_score < 85:
        return False, f"Company name '{company}' appears generic or non-business"

    if category in _UNACCEPTABLE_TYPES and lead_score < 85:
        return False, f"Category '{category}' with score {lead_score} is too uncertain"

    if not _has_saudi_signal(parsed, phone_info, url):
        return False, "No Saudi signal: no +966 phone and no Saudi location keywords"

    # Strict mode: requires +966 phone OR explicitly Saudi address on page
    if quality_mode == "strict" and not _is_saudi_phone(phone_info):
        combined = " ".join([parsed.get("page_text", ""), url, company]).lower()
        strong_saudi = any(
            kw in combined for kw in ("riyadh", "jeddah", "dammam", "+966", "ksa")
        )
        if not strong_saudi:
            return False, (
                "Strict mode: no +966 phone and no verified Saudi city. "
                "Use --quality-mode balanced to allow keyword-only Saudi signals."
            )

    # --- Accepted ---
    reasons: list[str] = []
    if _is_saudi_phone(phone_info):
        reasons.append("Saudi phone (+966) confirmed")
    if parsed.get("city"):
        reasons.append(f"Saudi city '{parsed['city']}' found")
    if category not in _UNACCEPTABLE_TYPES:
        reasons.append(f"Institution type: {category}")
    if not reasons:
        reasons.append("Saudi keywords present in page content")

    return True, "; ".join(reasons)
