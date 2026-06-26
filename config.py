# config.py — Saudi education lead intelligence configuration for 3M Consulting
import os

# Load .env file if it exists (optional — python-dotenv not required)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Target and quality settings
# ---------------------------------------------------------------------------
TARGET_COUNTRY = "Saudi Arabia"
TARGET_PHONE_PREFIX = "+966"
ALLOW_NON_SAUDI_ONLY_IF_SAUDI_EDUCATION_CONTEXT = True

DEFAULT_QUALITY_MODE = "balanced"
MIN_LEAD_SCORE_STRICT = 70
MIN_LEAD_SCORE_BALANCED = 50

# ---------------------------------------------------------------------------
# Output files
# ---------------------------------------------------------------------------
ACCEPTED_OUTPUT = "output/saudi_education_leads.csv"    # accepted only
REJECTED_OUTPUT = "output/rejected_leads.csv"            # rejected only
ALL_OUTPUT      = "output/education_leads.csv"           # all leads combined

# ---------------------------------------------------------------------------
# HTTP / crawling settings
# ---------------------------------------------------------------------------
RATE_LIMIT_SECONDS    = 3
REQUEST_TIMEOUT       = 15
MAX_RESULTS_PER_QUERY = 10
MAX_PAGES_PER_DOMAIN  = 3
REQUEST_RETRIES       = 3

# ---------------------------------------------------------------------------
# API keys — loaded from environment variables / .env file ONLY
# ---------------------------------------------------------------------------
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
GOOGLE_CSE_ID  = os.environ.get("GOOGLE_CSE_ID", "")
BING_API_KEY   = os.environ.get("BING_API_KEY", "")

# ---------------------------------------------------------------------------
# User-Agent strings
# ---------------------------------------------------------------------------
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

USER_AGENTS: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 OPR/110.0.0.0",
]

# ---------------------------------------------------------------------------
# Search queries — Saudi education sector, English + Arabic
# ---------------------------------------------------------------------------
DEFAULT_QUERIES: list[str] = [
    # General institution + contact queries
    "Saudi Arabia university HR contact email",
    "Saudi private school principal contact email phone",
    "Saudi international school careers HR contact",
    "Saudi training center recruitment contact",
    "Saudi vocational institute HR email",
    "Riyadh university faculty recruitment contact",
    "Jeddah private school HR email",
    "Dammam educational institution careers contact",
    "site:.sa university careers contact email",
    "site:.sa school HR email phone",
    # LinkedIn footprints
    "site:linkedin.com Saudi university HR",
    "site:linkedin.com Saudi school principal",
    "site:linkedin.com faculty affairs Saudi Arabia",
    "site:linkedin.com recruitment manager university Saudi",
    "site:linkedin.com academic director Saudi Arabia",
    "site:linkedin.com/company Saudi university",
    "site:linkedin.com/company Saudi international school",
    # Quoted footprints
    '"Saudi university careers"',
    '"Saudi school careers"',
    '"Saudi academic jobs"',
    '"Faculty recruitment Saudi Arabia"',
    '"teacher recruitment Saudi Arabia"',
    '"academic staff Saudi Arabia"',
    # Arabic queries
    "جامعة السعودية قسم التوظيف",
    "مدرسة خاصة الرياض تواصل",
    "مركز تدريب الرياض موارد بشرية",
    "جامعة جدة التوظيف",
    "مؤسسات التعليم العالي السعودية",
    "توظيف معلمين السعودية",
    "مدارس دولية الرياض وظائف",
]

# ---------------------------------------------------------------------------
# Fallback seed URLs — used when NO API key and NO search library available
# ---------------------------------------------------------------------------
SEED_URLS: list[str] = [
    # Add known Saudi education institution URLs here
]

# ---------------------------------------------------------------------------
# Saudi location signals (English + Arabic) — unchanged from original
# ---------------------------------------------------------------------------
SAUDI_LOCATION_KEYWORDS: list[str] = [
    "saudi arabia", "ksa", "kingdom of saudi arabia",
    "riyadh", "jeddah", "dammam", "khobar", "makkah", "madinah",
    "mecca", "medina", "taif", "tabuk", "abha", "al khobar",
    "jubail", "yanbu", "qassim", "al qassim", "najran", "hail",
    "saudi", "saudi education", "saudi university", "saudi school",
    "recruitment to saudi", "jobs in saudi", "work in saudi",
    "السعودية", "المملكة العربية السعودية", "الرياض", "جدة",
    "الدمام", "الخبر", "مكة", "المدينة", "الطائف", "تبوك",
    "أبها", "الجبيل", "ينبع", "القصيم", "نجران", "حائل",
]

SAUDI_CITIES: list[str] = [
    "Riyadh", "Jeddah", "Dammam", "Khobar", "Al Khobar",
    "Makkah", "Mecca", "Madinah", "Medina", "Taif", "Tabuk",
    "Abha", "Jubail", "Yanbu", "Qassim", "Al Qassim", "Najran", "Hail",
]

# ---------------------------------------------------------------------------
# Domain blacklist — domains to skip entirely when scraping
# LinkedIn company pages are captured (not scraped) — NOT listed here
# ---------------------------------------------------------------------------
BLACKLISTED_DOMAINS: list[str] = [
    "office.com", "microsoft.com",
    "trade.gov",
    "wikipedia.org", "wikimedia.org",
    "kaufda.de", "weekli.de",
    "facebook.com", "instagram.com",
    "x.com", "twitter.com", "youtube.com", "tiktok.com",
    "medium.com", "blogspot.com", "wordpress.com",
    "researchgate.net", "pubmed.ncbi.nlm.nih.gov",
    "google.com", "bing.com", "yahoo.com",
    "indeed.com", "glassdoor.com", "ziprecruiter.com", "monster.com",
    "bayt.com", "naukrigulf.com",
    "amazon.com", "quora.com", "reddit.com",
]

BLACKLISTED_URL_PATTERNS: list[str] = [
    "/article/", "/articles/",
    "/blog/",    "/blogs/",
    "/news/",
    "/guide/",   "/guides/",
    "/report/",  "/reports/",
    "/practice-policy/",
    "/encyclopedia/",
    "/wiki/",
    "/press-release/",
]
