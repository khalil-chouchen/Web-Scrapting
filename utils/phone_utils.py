# utils/phone_utils.py
# Normalises raw phone strings to international E.164 format, classifies by
# country, and generates WhatsApp links for Saudi mobile numbers.

import re
import html
import logging

import phonenumbers
from phonenumbers import PhoneNumberFormat

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Country prefix → name mapping, sorted longest-first to prevent short
# prefixes from matching before longer ones (e.g. +92 vs +966).
# ---------------------------------------------------------------------------
_COUNTRY_PREFIXES_RAW: dict[str, str] = {
    "+966": "Saudi Arabia",
    "+971": "UAE",
    "+974": "Qatar",
    "+965": "Kuwait",
    "+968": "Oman",
    "+973": "Bahrain",
    "+961": "Lebanon",
    "+212": "Morocco",
    "+216": "Tunisia",
    "+20":  "Egypt",
    "+92":  "Pakistan",
    "+91":  "India",
    "+44":  "UK",
    "+1":   "USA/Canada",
}

COUNTRY_PREFIXES: list[tuple[str, str]] = sorted(
    _COUNTRY_PREFIXES_RAW.items(),
    key=lambda item: len(item[0]),
    reverse=True,
)

# Saudi mobile numbers start with +9665
_SAUDI_MOBILE_PREFIX = "+9665"

# Gulf mobile prefixes eligible for WhatsApp heuristic
_WHATSAPP_MOBILE_PREFIXES = (
    "+9665",   # Saudi mobile
    "+9714",   # UAE mobile
    "+9715",   # UAE mobile
    "+9743",   # Qatar mobile
    "+9744",   # Qatar mobile
    "+96550",  # Kuwait mobile
    "+96860",  # Oman mobile
)


def _clean(raw: str) -> str:
    """Strip HTML entities and all non-digit characters except a leading +."""
    raw = html.unescape(raw)
    raw = re.sub(r'[^\d+]', '', raw)
    return raw


def normalize_phone(raw: str) -> str | None:
    """
    Normalise a raw phone string to E.164 international format.

    Rules (applied in priority order):
    1. Starts with '+' → validate as-is
    2. Starts with '00' → replace '00' with '+'
    3. Starts with '05' and 10 digits → Saudi mobile: +9665XXXXXXXX
    4. Starts with '5' and 9 digits  → Saudi mobile: +9665XXXXXXXX
    5. Starts with '966' and ≥12 digits → prepend '+'
    6. Fallback: phonenumbers.parse() with SA region hint

    Returns None if the number cannot be validated.
    """
    cleaned = _clean(raw)
    if not cleaned:
        return None

    if cleaned.startswith("+"):
        number = cleaned
    elif cleaned.startswith("00"):
        number = "+" + cleaned[2:]
    elif cleaned.startswith("05") and len(cleaned) == 10:
        number = "+9665" + cleaned[2:]
    elif cleaned.startswith("5") and len(cleaned) == 9:
        number = "+9665" + cleaned[1:]
    elif cleaned.startswith("966") and len(cleaned) >= 12:
        number = "+" + cleaned
    else:
        try:
            parsed = phonenumbers.parse(cleaned, "SA")
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        except phonenumbers.phonenumberutil.NumberParseException:
            pass
        return None

    try:
        parsed = phonenumbers.parse(number, None)
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
    except phonenumbers.phonenumberutil.NumberParseException:
        pass

    return None


def classify_country(international: str) -> str:
    """Match the E.164 number against COUNTRY_PREFIXES (longest first)."""
    for prefix, country in COUNTRY_PREFIXES:
        if international.startswith(prefix):
            return country
    return "Unknown"


def is_saudi_phone(international: str) -> bool:
    """Return True if the number has a Saudi Arabia country code (+966)."""
    return international.startswith("+966")


def is_whatsapp_possible(international: str) -> bool:
    """Heuristic: True if the number is a known Gulf mobile prefix."""
    return any(international.startswith(p) for p in _WHATSAPP_MOBILE_PREFIXES)


def get_whatsapp_link(international: str) -> str | None:
    """
    Generate a wa.me deep link for Saudi mobile numbers (+9665...).
    Returns None for non-mobile or non-Saudi numbers.
    """
    if international.startswith("+9665"):
        digits = international[1:]  # strip the leading +
        return f"https://wa.me/{digits}"
    return None


def process_phones(raw_phones: list[str]) -> list[dict]:
    """
    Process a list of raw phone strings.

    For each:
    1. Normalise to E.164.
    2. Classify country.
    3. Determine Saudi status and WhatsApp link.

    Deduplicates by normalised international number.
    Returns list of dicts with keys:
        international, phone_country, is_saudi_phone, whatsapp, whatsapp_link
    """
    results: list[dict] = []
    seen: set[str] = set()

    for raw in raw_phones:
        normalized = normalize_phone(raw)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)

        results.append({
            "international":  normalized,
            "phone_country":  classify_country(normalized),
            "is_saudi_phone": is_saudi_phone(normalized),
            "whatsapp":       is_whatsapp_possible(normalized),
            "whatsapp_link":  get_whatsapp_link(normalized),
        })

    return results
