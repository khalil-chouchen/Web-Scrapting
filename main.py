#!/usr/bin/env python3
# main.py — Saudi education lead intelligence pipeline for 3M Consulting
#
# Pipeline stages:
#   1. Search    — multi-source cascade (Google CSE → Bing API → library → HTML → seeds)
#   2. Scrape    — robots.txt compliant, rate-limited, retry-enabled
#   3. Classify  — keyword scoring into Saudi education institution types
#   4. Score     — 100-point confidence score
#   5. Filter    — Saudi relevance gate + contact/education method check
#   6. Export    — three CSVs: all leads, accepted only, rejected only
#
# LinkedIn company pages from search results are CAPTURED but NOT scraped.
# Facebook pages are processed only from the user-supplied facebook_pages.txt.
#
# Usage:
#   python main.py
#   python main.py --quality-mode strict --max-results 100
#   python main.py --query "Saudi university HR email" --min-score 70
#   python main.py --facebook-list facebook_pages.txt

import argparse
import logging
import sys
import urllib.parse

import requests

import config
from scrapers.search import (
    get_search_results,
    get_seed_results,
    deduplicate_results,
    _is_linkedin_company,
)
from scrapers.website_scraper import fetch_page, fetch_contact_subpages
from scrapers.parser import parse_page, merge_parsed, extract_saudi_city
from scrapers.facebook_scraper import scrape_facebook_page, load_facebook_urls
from utils.phone_utils import process_phones
from utils.email_utils import filter_and_rank_emails
from utils.classifier import classify_organization
from utils.lead_scorer import score_lead, DEFAULT_MIN_SCORE
from utils.lead_filter import is_saudi_relevant_lead
from utils.csv_writer import (
    build_lead_row,
    write_accepted_leads,
    write_rejected_leads,
    write_all_leads,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)-8s %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("requests").setLevel(logging.WARNING)
logging.getLogger("tldextract").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="education-lead-finder",
        description=(
            "Saudi education lead intelligence system — 3M Consulting.\n"
            "Finds and scores Saudi universities, schools, training centers,\n"
            "and educational institutions seeking academic staff."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python main.py\n"
            "  python main.py --quality-mode balanced --max-results 100\n"
            "  python main.py --query \"Saudi university HR email\" --min-score 70\n"
            "  python main.py --facebook-list facebook_pages.txt\n"
        ),
    )
    parser.add_argument("--query", type=str, default=None,
                        help="Single custom search query (overrides config defaults).")
    parser.add_argument("--country", type=str, default=config.TARGET_COUNTRY,
                        help=f"Target country (default: {config.TARGET_COUNTRY}).")
    parser.add_argument("--max-results", type=int, default=50, dest="max_results",
                        help="Maximum unique web URLs to scrape (default: 50).")
    parser.add_argument("--output", type=str, default=config.ACCEPTED_OUTPUT,
                        help=f"Accepted leads CSV (default: {config.ACCEPTED_OUTPUT}).")
    parser.add_argument("--rejected-output", type=str, default=config.REJECTED_OUTPUT,
                        dest="rejected_output",
                        help=f"Rejected leads CSV (default: {config.REJECTED_OUTPUT}).")
    parser.add_argument("--all-output", type=str, default=config.ALL_OUTPUT,
                        dest="all_output",
                        help=f"All leads CSV (default: {config.ALL_OUTPUT}).")
    parser.add_argument("--quality-mode", type=str, choices=["strict", "balanced"],
                        default=config.DEFAULT_QUALITY_MODE, dest="quality_mode",
                        help=(
                            "strict   — requires +966 phone OR verified Saudi city.\n"
                            "balanced — accepts Saudi keyword signals.\n"
                            f"Default: {config.DEFAULT_QUALITY_MODE}"
                        ))
    parser.add_argument("--min-score", type=int, default=None, dest="min_score",
                        help=(
                            "Override minimum confidence score. "
                            f"Strict default: {config.MIN_LEAD_SCORE_STRICT}, "
                            f"Balanced default: {config.MIN_LEAD_SCORE_BALANCED}."
                        ))
    parser.add_argument("--facebook-list", type=str, default=None, dest="facebook_list",
                        help="Path to file with public Facebook business page URLs.")
    return parser.parse_args()


def _resolve_min_score(args: argparse.Namespace) -> int:
    if args.min_score is not None:
        return args.min_score
    return (
        config.MIN_LEAD_SCORE_STRICT
        if args.quality_mode == "strict"
        else config.MIN_LEAD_SCORE_BALANCED
    )


def _build_query_list(args: argparse.Namespace) -> list[str]:
    return [args.query] if args.query else config.DEFAULT_QUERIES


# ---------------------------------------------------------------------------
# LinkedIn URL helpers (URL captured only — no scraping)
# ---------------------------------------------------------------------------

def _name_from_linkedin_url(url: str) -> str:
    try:
        path = urllib.parse.urlparse(url).path.strip("/")
        parts = path.split("/")
        if "company" in parts:
            idx = parts.index("company")
            if idx + 1 < len(parts):
                slug = parts[idx + 1].split("?")[0]
                return slug.replace("-", " ").replace("_", " ").title()
    except Exception:
        pass
    return "Unknown"


def process_linkedin_result(
    result: dict,
    min_score: int,
    quality_mode: str,
) -> tuple[list[dict], list[dict]]:
    """Build a partial lead from a LinkedIn company URL (no HTTP requests)."""
    url     = result["url"]
    snippet = result.get("snippet", "")

    parsed: dict = {
        "company_name":         _name_from_linkedin_url(url),
        "phones_raw":           [],
        "emails_raw":           [],
        "whatsapp":             None,
        "contact_links":        [],
        "careers_links":        [],
        "page_text":            snippet,
        "city":                 extract_saudi_city(snippet),
        "source_type":          "LinkedIn Company Page",
        "evidence_text":        snippet[:300] if snippet else "",
        "linkedin_company_url": url,
        "facebook_page_url":    "",
        "contact_page_url":     "",
        "careers_page_url":     "",
        "decision_maker_name":  "",
        "decision_maker_role":  "",
        "source_platform":      "LinkedIn",
    }

    institution_type = classify_organization(snippet, url, parsed["company_name"])
    confidence_score, _ = score_lead(parsed, None, "", url, institution_type)
    accepted_flag, reason = is_saudi_relevant_lead(
        parsed, None, "", url, confidence_score, min_score, institution_type, quality_mode,
    )

    row = build_lead_row(
        parsed=parsed,
        phone_info=None,
        email="",
        source_url=url,
        lead_type=institution_type,
        confidence_score=confidence_score,
        rejection_reason="" if accepted_flag else reason,
    )

    return ([row], []) if accepted_flag else ([], [row])


# ---------------------------------------------------------------------------
# Per-URL web scrape pipeline
# ---------------------------------------------------------------------------

def process_url(
    url: str,
    source_platform: str,
    session: requests.Session,
    min_score: int,
    quality_mode: str,
) -> tuple[list[dict], list[dict], bool]:
    """
    Scrape one URL and return (accepted_rows, rejected_rows, was_scraped).
    """
    soup = fetch_page(url, session)
    if soup is None:
        return [], [], False

    parsed = parse_page(soup, url)
    parsed["source_platform"] = source_platform

    # Enrich with contact/careers sub-pages (same-domain, capped)
    sub_links = list(dict.fromkeys(parsed["contact_links"] + parsed["careers_links"]))
    if sub_links:
        sub_soups = fetch_contact_subpages(url, session, sub_links)
        for sub in sub_soups:
            parsed = merge_parsed(parsed, parse_page(sub, url))

    phone_infos   = process_phones(parsed["phones_raw"])
    emails        = filter_and_rank_emails(parsed["emails_raw"])
    institution_type = classify_organization(
        parsed["page_text"], url, parsed["company_name"]
    )

    best_phone = phone_infos[0] if phone_infos else None

    if emails:
        candidates = [(best_phone, e) for e in emails]
    elif phone_infos:
        candidates = [(p, "") for p in phone_infos]
    else:
        candidates = [(None, "")]

    accepted: list[dict] = []
    rejected: list[dict] = []

    for phone_info, email in candidates:
        confidence_score, _ = score_lead(
            parsed, phone_info, email, url, institution_type
        )
        accepted_flag, reason = is_saudi_relevant_lead(
            parsed, phone_info, email, url,
            confidence_score, min_score, institution_type, quality_mode,
        )
        row = build_lead_row(
            parsed=parsed,
            phone_info=phone_info,
            email=email,
            source_url=url,
            lead_type=institution_type,
            confidence_score=confidence_score,
            rejection_reason="" if accepted_flag else reason,
        )
        if accepted_flag:
            accepted.append(row)
        else:
            rejected.append(row)

    return accepted, rejected, True


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run_pipeline(args: argparse.Namespace) -> None:
    min_score = _resolve_min_score(args)
    queries   = _build_query_list(args)
    fb_urls   = load_facebook_urls(args.facebook_list) if args.facebook_list else []

    print(f"\n{'='*65}")
    print("  Saudi Education Lead Intelligence — 3M Consulting")
    print(f"{'='*65}")
    print(f"  Mode        : {args.quality_mode.upper()} (min score: {min_score})")
    print(f"  Queries     : {len(queries)}")
    print(f"  Max URLs    : {args.max_results}")
    if fb_urls:
        print(f"  Facebook    : {len(fb_urls)} page(s) from {args.facebook_list}")

    backend = (
        "Google Custom Search API" if (config.GOOGLE_API_KEY and config.GOOGLE_CSE_ID)
        else "Bing Search API"      if config.BING_API_KEY
        else "googlesearch library / Bing HTML"
    )
    print(f"  Search via  : {backend}")
    print(f"  Accepted →  : {args.output}")
    print(f"  Rejected →  : {args.rejected_output}")
    print(f"  All leads → : {args.all_output}")
    print(f"{'='*65}\n")

    # ------------------------------------------------------------------
    # Stage 1: Collect search results
    # ------------------------------------------------------------------
    all_results: list[dict] = []

    for i, query in enumerate(queries, 1):
        print(f"[Search {i:>2}/{len(queries)}] {query!r}")
        results = get_search_results(query, num_results=config.MAX_RESULTS_PER_QUERY)
        all_results.extend(results)
        logger.info(f"  → {len(results)} results")

    seeds = get_seed_results()
    if seeds:
        print(f"\n  + {len(seeds)} seed URL(s) from config.")
        all_results.extend(seeds)

    all_results = deduplicate_results(all_results)

    linkedin_results = [r for r in all_results if _is_linkedin_company(r["url"])]
    web_results      = [r for r in all_results if not _is_linkedin_company(r["url"])]
    web_results      = web_results[: args.max_results]

    total_urls_found = len(web_results) + len(linkedin_results)
    print(f"\n  {len(web_results)} web URLs + {len(linkedin_results)} LinkedIn URLs to process.\n")

    # ------------------------------------------------------------------
    # Stage 2: Process leads
    # ------------------------------------------------------------------
    all_accepted: list[dict] = []
    all_rejected: list[dict] = []
    total_scraped = 0

    with requests.Session() as session:

        # --- LinkedIn company URLs (URL captured only) ---
        if linkedin_results:
            print(f"--- LinkedIn company pages ({len(linkedin_results)}) ---\n")
            for idx, result in enumerate(linkedin_results, 1):
                url = result["url"]
                print(f"[LI {idx:>2}/{len(linkedin_results)}] {url}")
                try:
                    accepted, rejected = process_linkedin_result(
                        result, min_score, args.quality_mode
                    )
                    all_accepted.extend(accepted)
                    all_rejected.extend(rejected)
                    if accepted:
                        row = accepted[0]
                        print(f"  ✓ ACCEPTED  score={row['confidence_score']}  {row['institution_type']}")
                    else:
                        print(f"  ✗ rejected — {rejected[-1]['rejection_reason'][:80]}")
                except Exception as exc:
                    logger.error(f"LinkedIn error on {url}: {exc}")
            print()

        # --- Facebook pages ---
        if fb_urls:
            print(f"--- Facebook pages ({len(fb_urls)}) ---\n")
            for idx, fb_url in enumerate(fb_urls, 1):
                print(f"[FB {idx:>2}/{len(fb_urls)}] {fb_url}")
                try:
                    parsed = scrape_facebook_page(fb_url, session)
                    phone_infos = process_phones(parsed["phones_raw"])
                    emails = filter_and_rank_emails(parsed["emails_raw"])
                    institution_type = classify_organization(
                        parsed["page_text"], fb_url, parsed["company_name"]
                    )

                    best_phone = phone_infos[0] if phone_infos else None
                    if emails:
                        candidates = [(best_phone, e) for e in emails]
                    elif phone_infos:
                        candidates = [(p, "") for p in phone_infos]
                    else:
                        candidates = [(None, "")]

                    for phone_info, email in candidates:
                        confidence_score, _ = score_lead(
                            parsed, phone_info, email, fb_url, institution_type
                        )
                        accepted_flag, reason = is_saudi_relevant_lead(
                            parsed, phone_info, email, fb_url,
                            confidence_score, min_score, institution_type, args.quality_mode,
                        )
                        row = build_lead_row(
                            parsed=parsed,
                            phone_info=phone_info,
                            email=email,
                            source_url=fb_url,
                            lead_type=institution_type,
                            confidence_score=confidence_score,
                            rejection_reason="" if accepted_flag else reason,
                        )
                        if accepted_flag:
                            all_accepted.append(row)
                            print(f"  ✓ ACCEPTED  score={confidence_score}  {institution_type}")
                        else:
                            all_rejected.append(row)
                            print(f"  ✗ rejected — {reason[:80]}")

                except Exception as exc:
                    logger.error(f"Facebook error on {fb_url}: {exc}")
            print()

        # --- Web search results ---
        if web_results:
            print(f"--- Web scrape ({len(web_results)} URLs) ---\n")
            for idx, result in enumerate(web_results, 1):
                url             = result["url"]
                source_platform = result.get("source_platform", "Web")
                print(f"[{idx:>3}/{len(web_results)}] {url}")
                try:
                    accepted, rejected, was_scraped = process_url(
                        url, source_platform, session, min_score, args.quality_mode
                    )
                    if was_scraped:
                        total_scraped += 1

                    all_accepted.extend(accepted)
                    all_rejected.extend(rejected)

                    if accepted:
                        for row in accepted:
                            sc  = row["confidence_score"]
                            it  = row["institution_type"]
                            ph  = row["phone"] or "–"
                            em  = row["email"] or "–"
                            dm  = row["decision_maker_name"]
                            print(f"  ✓ ACCEPTED  score={sc}  {it}")
                            print(f"    phone={ph}  email={em}"
                                  + (f"  contact={dm}" if dm else ""))
                    else:
                        last_reason = (
                            all_rejected[-1]["rejection_reason"]
                            if all_rejected else "unknown"
                        )
                        print(f"  ✗ rejected — {last_reason[:80]}")

                except Exception as exc:
                    logger.error(f"Unexpected error on {url}: {exc}")

    if not all_accepted and not all_rejected:
        print("\nNo leads found. Check internet connection or try a different query.\n")
        return

    # ------------------------------------------------------------------
    # Stage 3: Export CSVs
    # ------------------------------------------------------------------
    print(f"\n{'='*65}")
    accepted_count = write_accepted_leads(all_accepted, args.output)
    rejected_count = write_rejected_leads(all_rejected, args.rejected_output)
    all_count      = write_all_leads(all_accepted, all_rejected, args.all_output)

    # ------------------------------------------------------------------
    # Stage 4: Final report
    # ------------------------------------------------------------------
    print(f"\n{'='*65}")
    print("  FINAL REPORT")
    print(f"{'='*65}")
    print(f"  Total URLs found    : {total_urls_found:>5}")
    print(f"  Websites scraped    : {total_scraped:>5}")
    print(f"  Accepted leads      : {len(all_accepted):>5}  → {args.output}")
    print(f"  Rejected leads      : {len(all_rejected):>5}  → {args.rejected_output}")
    print(f"  All leads CSV       : {all_count:>5}  → {args.all_output}")

    if all_accepted:
        top10 = sorted(
            all_accepted,
            key=lambda r: r["confidence_score"],
            reverse=True,
        )[:10]
        print(f"\n  TOP {min(10, len(top10))} LEADS BY CONFIDENCE SCORE")
        print(f"  {'Score':>5}  {'Institution Type':<35}  {'Company'}")
        print(f"  {'-'*5}  {'-'*35}  {'-'*30}")
        for row in top10:
            sc = row["confidence_score"]
            it = str(row["institution_type"])[:35]
            co = str(row["company_name"])[:30]
            print(f"  {sc:>5}  {it:<35}  {co}")

    print(f"{'='*65}\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    args = parse_args()
    run_pipeline(args)
