# utils/csv_writer.py
# Builds education lead rows, deduplicates, and writes three CSV files:
#   - saudi_education_leads.csv   (accepted only)
#   - rejected_leads.csv          (rejected only)
#   - education_leads.csv         (all — accepted + rejected)
#
# All three files share the same column schema.
# Deduplication keeps the highest confidence_score row per unique identifier.

import os
import logging
import re
from typing import Optional

import pandas as pd
import tldextract

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Unified column schema (matches spec)
# ---------------------------------------------------------------------------
CSV_COLUMNS: list[str] = [
    "company_name",
    "institution_type",       # was lead_type — education sector classification
    "country",
    "city",
    "website",
    "source_url",
    "source_platform",
    "email",
    "phone",
    "whatsapp",
    "linkedin_company_url",
    "facebook_page_url",
    "careers_page_url",       # new — direct link to vacancies/hiring page
    "contact_page_url",
    "decision_maker_name",    # new — named contact if extractable
    "decision_maker_role",    # new — their job title
    "evidence_text",
    "confidence_score",
    "rejection_reason",       # empty for accepted; populated for rejected
]


# ---------------------------------------------------------------------------
# Row builder
# ---------------------------------------------------------------------------

def _root_domain(url: str) -> str:
    try:
        ext = tldextract.extract(url)
        if ext.domain and ext.suffix:
            return f"{ext.domain}.{ext.suffix}"
    except Exception:
        pass
    return url


def build_lead_row(
    parsed: dict,
    phone_info: Optional[dict],
    email: str,
    source_url: str,
    lead_type: str,
    confidence_score: int,
    rejection_reason: str,
) -> dict:
    """
    Build a single unified lead row for any of the three CSV files.
    rejection_reason is empty for accepted leads, non-empty for rejected.
    """
    phone = phone_info["international"] if phone_info else ""

    whatsapp = ""
    if phone_info and phone_info.get("whatsapp_link"):
        whatsapp = phone_info["whatsapp_link"]
    elif parsed.get("whatsapp"):
        whatsapp = f"https://wa.me/{parsed['whatsapp']}"

    return {
        "company_name":         parsed.get("company_name", ""),
        "institution_type":     lead_type,
        "country":              "Saudi Arabia",
        "city":                 parsed.get("city", ""),
        "website":              _root_domain(source_url),
        "source_url":           source_url,
        "source_platform":      parsed.get("source_platform", "Web"),
        "email":                email,
        "phone":                phone,
        "whatsapp":             whatsapp,
        "linkedin_company_url": parsed.get("linkedin_company_url", ""),
        "facebook_page_url":    parsed.get("facebook_page_url", ""),
        "careers_page_url":     parsed.get("careers_page_url", ""),
        "contact_page_url":     parsed.get("contact_page_url", ""),
        "decision_maker_name":  parsed.get("decision_maker_name", ""),
        "decision_maker_role":  parsed.get("decision_maker_role", ""),
        "evidence_text":        parsed.get("evidence_text", "")[:300],
        "confidence_score":     confidence_score,
        "rejection_reason":     rejection_reason,
    }


# ---------------------------------------------------------------------------
# Smart deduplication
# ---------------------------------------------------------------------------

def _normalize_name(name: str) -> str:
    name = name.lower().strip()
    name = re.sub(r'[-_]', ' ', name)
    name = re.sub(r'\s+', ' ', name)
    name = re.sub(
        r'\b(ltd|llc|inc|co|corp|group|international|est|company|university|college|school)\b\.?',
        '', name,
    )
    return name.strip()


def _deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """
    Keep the highest confidence_score row per unique (company_name, website, email, phone).
    """
    if df.empty:
        return df

    df = df.copy()
    df["confidence_score"] = (
        pd.to_numeric(df["confidence_score"], errors="coerce").fillna(0).astype(int)
    )
    df = df.sort_values("confidence_score", ascending=False).reset_index(drop=True)

    seen_names:   dict[str, int] = {}
    seen_domains: dict[str, int] = {}
    seen_emails:  dict[str, int] = {}
    seen_phones:  dict[str, int] = {}
    kept: list[dict] = []

    for _, row in df.iterrows():
        row_dict = row.to_dict()

        name   = _normalize_name(str(row_dict.get("company_name") or ""))
        domain = str(row_dict.get("website") or "").strip().lower()
        email  = str(row_dict.get("email") or "").strip().lower()
        phone  = str(row_dict.get("phone") or "").strip()

        is_dup = (
            (name   and name   in seen_names)
            or (domain and domain in seen_domains)
            or (email  and email  in seen_emails)
            or (phone  and phone  in seen_phones)
        )

        if is_dup:
            continue

        idx = len(kept)
        kept.append(row_dict)
        if name:
            seen_names[name]     = idx
        if domain:
            seen_domains[domain] = idx
        if email:
            seen_emails[email]   = idx
        if phone:
            seen_phones[phone]   = idx

    return pd.DataFrame(kept, columns=df.columns) if kept else df.iloc[0:0]


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------

def _ensure_dir(filepath: str) -> None:
    parent = os.path.dirname(filepath)
    if parent:
        os.makedirs(parent, exist_ok=True)


def _load_existing(filepath: str) -> pd.DataFrame:
    if os.path.exists(filepath):
        try:
            return pd.read_csv(filepath, encoding="utf-8-sig", dtype=str).fillna("")
        except Exception as exc:
            logger.warning(f"Could not read existing CSV ({exc}) — starting fresh.")
    return pd.DataFrame(columns=CSV_COLUMNS)


# ---------------------------------------------------------------------------
# Public write functions
# ---------------------------------------------------------------------------

def write_accepted_leads(leads: list[dict], filepath: str) -> int:
    if not leads:
        logger.info("No accepted leads to write.")
        return 0

    _ensure_dir(filepath)
    new_df = pd.DataFrame(leads).reindex(columns=CSV_COLUMNS, fill_value="")
    existing = _load_existing(filepath)
    before = len(existing)

    combined = pd.concat([existing, new_df], ignore_index=True)
    combined = combined.reindex(columns=CSV_COLUMNS, fill_value="")
    combined = _deduplicate(combined)
    combined.to_csv(filepath, index=False, encoding="utf-8-sig")

    net_new = len(combined) - before
    logger.info(f"Accepted CSV: {len(combined)} rows ({net_new:+d} net-new) → {filepath}")
    return net_new


def write_rejected_leads(leads: list[dict], filepath: str) -> int:
    if not leads:
        return 0

    _ensure_dir(filepath)
    new_df = pd.DataFrame(leads).reindex(columns=CSV_COLUMNS, fill_value="")
    existing = _load_existing(filepath)
    before = len(existing)

    combined = pd.concat([existing, new_df], ignore_index=True)
    combined = combined.reindex(columns=CSV_COLUMNS, fill_value="")
    combined = combined.drop_duplicates(
        subset=["source_url", "rejection_reason"], keep="first"
    )
    combined.to_csv(filepath, index=False, encoding="utf-8-sig")

    net_new = len(combined) - before
    logger.info(f"Rejected CSV: {len(combined)} rows ({net_new:+d} net-new) → {filepath}")
    return net_new


def write_all_leads(accepted: list[dict], rejected: list[dict], filepath: str) -> int:
    all_leads = accepted + rejected
    if not all_leads:
        return 0

    _ensure_dir(filepath)
    df = pd.DataFrame(all_leads).reindex(columns=CSV_COLUMNS, fill_value="")
    df.to_csv(filepath, index=False, encoding="utf-8-sig")

    logger.info(f"All leads CSV: {len(df)} rows → {filepath}")
    return len(df)


# ---------------------------------------------------------------------------
# Backward-compat stubs (used if any legacy call remains in main.py)
# ---------------------------------------------------------------------------

def build_accepted_row(parsed, phone_info, email, source_url, category,
                       lead_score, score_reasons, saudi_relevance_reason, email_type):
    return build_lead_row(parsed, phone_info, email, source_url, category, lead_score, "")


def build_rejected_row(parsed, phone_info, email, source_url, category,
                       lead_score, score_reasons, reject_reason):
    return build_lead_row(parsed, phone_info, email, source_url, category, lead_score, reject_reason)
