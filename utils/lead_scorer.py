# utils/lead_scorer.py
# 100-point confidence scoring for Saudi education sector leads.
#
# Point breakdown (max 100):
#   +30  Education relevance   — education/academic keywords in page
#   +25  Hiring/vacancy signal — recruitment/hiring/careers keywords in page
#   +15  Saudi relevance       — Saudi location keywords or +966 phone
#   +10  Has email             — at least one valid email found
#   +10  Has phone or WhatsApp — phone number or WhatsApp link found
#    +5  Has LinkedIn company  — linkedin_company_url populated
#    +5  Has Facebook page     — facebook_page_url populated
#
# Bonus signals (applied on top, capped at 100):
#   +5   Active careers/vacancies page found on site
#   +5   Decision-maker name extracted

import logging

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Weights
# ---------------------------------------------------------------------------
W_EDUCATION   = 30
W_HIRING      = 25
W_SAUDI       = 15
W_EMAIL       = 10
W_PHONE_OR_WA = 10
W_LINKEDIN    = 5
W_FACEBOOK    = 5
W_CAREERS_PAGE = 5   # bonus: active careers / vacancies page found
W_DECISION_MAKER = 5  # bonus: named decision-maker extracted

DEFAULT_MIN_SCORE = 50

# ---------------------------------------------------------------------------
# Keyword sets (education-sector)
# ---------------------------------------------------------------------------
_EDUCATION_KW: frozenset[str] = frozenset({
    "university", "college", "school", "education", "academic", "faculty",
    "professor", "lecturer", "teacher", "instructor", "dean", "principal",
    "curriculum", "campus", "student", "admission", "enrollment",
    "training center", "vocational", "e-learning", "distance learning",
    "language center", "international school",
    # Arabic
    "جامعة", "مدرسة", "كلية", "تعليم", "معلم", "أكاديمي",
    "مركز تدريب", "طالب",
})

_HIRING_KW: frozenset[str] = frozenset({
    "recruitment", "hiring", "vacancies", "vacancy", "job openings",
    "we are hiring", "join our team", "careers", "faculty positions",
    "teaching positions", "academic positions", "apply now",
    "teacher recruitment", "faculty recruitment",
    # Arabic
    "توظيف", "وظائف", "شواغر", "تقديم الطلبات",
})


def score_lead(
    parsed: dict,
    phone_info: dict | None,
    email: str,
    url: str,
    lead_type: str,
) -> tuple[int, list[str]]:
    """
    Compute a confidence score (0–100) for one education lead candidate.

    Parameters
    ----------
    parsed     : output of parser.parse_page()
    phone_info : one entry from phone_utils.process_phones() — or None
    email      : single validated email string (may be '')
    url        : source URL
    lead_type  : output of classifier.classify_organization()

    Returns
    -------
    (score, reasons)
    """
    score = 0
    reasons: list[str] = []

    combined = " ".join([
        parsed.get("page_text", ""),
        url,
        parsed.get("company_name", ""),
        parsed.get("evidence_text", ""),
    ]).lower()

    # +30 — Education relevance
    if any(kw in combined for kw in _EDUCATION_KW):
        score += W_EDUCATION
        reasons.append(f"+{W_EDUCATION}: education keywords found")

    # +25 — Hiring / vacancy signal
    if any(kw in combined for kw in _HIRING_KW):
        score += W_HIRING
        reasons.append(f"+{W_HIRING}: hiring/recruitment keywords found")

    # +15 — Saudi relevance
    has_saudi_kw    = any(kw in combined for kw in config.SAUDI_LOCATION_KEYWORDS)
    has_saudi_phone = bool(
        phone_info and phone_info.get("international", "").startswith("+966")
    )
    if has_saudi_kw or has_saudi_phone:
        score += W_SAUDI
        detail = "+966 phone" if has_saudi_phone else "Saudi location keywords"
        reasons.append(f"+{W_SAUDI}: Saudi relevance ({detail})")

    # +10 — Has email
    if email:
        score += W_EMAIL
        reasons.append(f"+{W_EMAIL}: email found")

    # +10 — Has phone or WhatsApp
    has_whatsapp = bool(
        parsed.get("whatsapp")
        or (phone_info and phone_info.get("whatsapp_link"))
    )
    if phone_info or has_whatsapp:
        score += W_PHONE_OR_WA
        reasons.append(f"+{W_PHONE_OR_WA}: phone/WhatsApp found")

    # +5 — LinkedIn company URL
    if parsed.get("linkedin_company_url"):
        score += W_LINKEDIN
        reasons.append(f"+{W_LINKEDIN}: LinkedIn company URL found")

    # +5 — Facebook page URL
    if parsed.get("facebook_page_url"):
        score += W_FACEBOOK
        reasons.append(f"+{W_FACEBOOK}: Facebook page URL found")

    # +5 bonus — Active careers/vacancies page on site
    if parsed.get("careers_page_url"):
        score += W_CAREERS_PAGE
        reasons.append(f"+{W_CAREERS_PAGE}: careers/vacancies page found")

    # +5 bonus — Named decision-maker extracted
    if parsed.get("decision_maker_name"):
        score += W_DECISION_MAKER
        reasons.append(
            f"+{W_DECISION_MAKER}: decision-maker found ({parsed['decision_maker_name']})"
        )

    return min(score, 100), reasons
