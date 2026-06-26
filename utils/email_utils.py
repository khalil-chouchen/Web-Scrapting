# utils/email_utils.py
# Filters junk/example emails, ranks business emails by relevance,
# and classifies emails by type for the output CSV.

import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Filter lists
# ---------------------------------------------------------------------------
JUNK_PREFIXES: frozenset[str] = frozenset({
    "test", "example", "noreply", "no-reply",
    "webmaster", "postmaster", "donotreply", "do-not-reply",
    "bounce", "mailer-daemon",
})

JUNK_DOMAINS: frozenset[str] = frozenset({
    "example.com", "test.com", "domain.com", "yourdomain.com",
    "email.com", "sample.com", "placeholder.com", "yourcompany.com",
    "yoursite.com", "company.com",
})

# Strong signal of a business contact address
HR_PREFIXES: frozenset[str] = frozenset({
    "hr", "careers", "career", "recruitment", "recruit",
    "jobs", "talent", "employment", "hiring",
})

# Acceptable general-contact prefixes
GENERAL_PREFIXES: frozenset[str] = frozenset({
    "info", "contact", "hello", "enquiries", "enquiry",
    "admin", "sales", "apply",
})

FREE_MAIL_DOMAINS: frozenset[str] = frozenset({
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "live.com", "icloud.com", "mail.com", "protonmail.com", "ymail.com",
})


# ---------------------------------------------------------------------------
# Core functions
# ---------------------------------------------------------------------------

def is_valid_email(email: str) -> bool:
    """
    Basic sanity checks:
    - Exactly one '@'
    - Local part not in JUNK_PREFIXES
    - Domain not in JUNK_DOMAINS
    - Domain contains at least one dot
    """
    if email.count("@") != 1:
        return False
    local, domain = email.rsplit("@", 1)
    if local in JUNK_PREFIXES:
        return False
    if domain in JUNK_DOMAINS:
        return False
    if "." not in domain:
        return False
    return True


def get_email_type(email: str) -> str:
    """
    Classify an email address into one of four types:

    HR/Recruitment      — prefix is hr, careers, recruitment, jobs, etc.
                          on a company domain (not free mail)
    General Business    — other prefix on a company domain
    Personal/Low Quality— any free-mail domain (gmail, yahoo, etc.)
    None                — empty string
    """
    if not email or email.strip() == "":
        return "None"

    local, domain = email.lower().rsplit("@", 1)
    is_free = domain in FREE_MAIL_DOMAINS

    if local in HR_PREFIXES and not is_free:
        return "HR/Recruitment"
    if is_free:
        return "Personal/Low Quality"
    # Company domain — could be general business or unknown prefix
    return "General Business"


def preference_score(email: str) -> int:
    """
    Sort key (lower = preferred):
    0  HR/Recruitment on company domain
    1  General prefix on company domain
    2  Any prefix on company domain
    3  Free-mail domain
    """
    local, domain = email.lower().rsplit("@", 1)
    is_free = domain in FREE_MAIL_DOMAINS

    if local in HR_PREFIXES and not is_free:
        return 0
    if local in GENERAL_PREFIXES and not is_free:
        return 1
    if not is_free:
        return 2
    return 3


def filter_and_rank_emails(emails: list[str]) -> list[str]:
    """
    1. Lowercase and deduplicate.
    2. Filter with is_valid_email().
    3. Sort by preference_score() — best first.
    """
    seen: set[str] = set()
    unique: list[str] = []
    for e in emails:
        lower = e.lower().strip()
        if lower and lower not in seen:
            seen.add(lower)
            unique.append(lower)

    valid = [e for e in unique if is_valid_email(e)]
    valid.sort(key=preference_score)
    return valid
