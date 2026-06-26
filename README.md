# Saudi Education Lead Intelligence Tool — 3M Consulting

Automated scraper that finds, scores, and exports Saudi Arabia education sector leads: universities, private schools, training centers, and educational groups that may need teachers, professors, and academic staff.

---

## Project Structure

```
healthcare-lead-finder/
├── .env                      ← API keys (never commit — in .gitignore)
├── .gitignore
├── README.md
├── requirements.txt
├── config.py                 ← All settings, queries, keywords, blacklists
├── main.py                   ← CLI entry point + pipeline + final report
├── facebook_pages.txt        ← Public Facebook business page URLs (user-supplied)
├── INSTALL_AND_RUN.bat       ← Windows one-click launcher
├── scrapers/
│   ├── search.py             ← Google CSE / Bing API / library / HTML / seeds
│   ├── website_scraper.py    ← robots.txt, retry, rate-limit, same-domain crawl
│   ├── parser.py             ← Phone, email, WhatsApp, social links, decision-maker
│   └── facebook_scraper.py   ← Public Facebook page extraction
├── utils/
│   ├── phone_utils.py        ← E.164 normalization, Saudi flag, WhatsApp links
│   ├── email_utils.py        ← Junk filter, ranking
│   ├── classifier.py         ← Keyword → institution_type
│   ├── lead_scorer.py        ← 100-point confidence score
│   ├── lead_filter.py        ← Saudi relevance + education gate
│   └── csv_writer.py         ← Three-CSV writer with deduplication
└── output/                   ← Generated at runtime (in .gitignore)
    ├── saudi_education_leads.csv  ← Accepted leads (open this first)
    ├── rejected_leads.csv         ← Rejected candidates with reasons
    └── education_leads.csv        ← All leads combined
```

---

## Requirements

- Python 3.10+
- Dependencies listed in `requirements.txt`

---

## Installation

```bash
pip install -r requirements.txt
```

Or on Windows, double-click `INSTALL_AND_RUN.bat`.

---

## API Keys

Create a `.env` file in the project root (copy from the template below):

```
GOOGLE_API_KEY=your-google-api-key
GOOGLE_CSE_ID=your-custom-search-engine-id
BING_API_KEY=your-bing-api-key
```

The tool works without keys (falls back to free scraping), but API keys give faster and more reliable results.

| Key | Where to get |
|-----|-------------|
| `GOOGLE_API_KEY` + `GOOGLE_CSE_ID` | console.cloud.google.com → Custom Search API |
| `BING_API_KEY` | portal.azure.com → Bing Search v7 |

> **Never commit `.env`** — it is listed in `.gitignore`.

---

## Usage

```bash
# Default run (balanced mode, 50 URLs)
python main.py

# Strict mode — requires +966 phone or verified Saudi city
python main.py --quality-mode strict --max-results 100

# Custom query
python main.py --query "Saudi university faculty recruitment email"

# Include Facebook business pages
python main.py --facebook-list facebook_pages.txt

# Full options
python main.py \
  --quality-mode balanced \
  --max-results 150 \
  --min-score 55 \
  --facebook-list facebook_pages.txt \
  --output output/saudi_education_leads.csv \
  --rejected-output output/rejected_leads.csv \
  --all-output output/education_leads.csv
```

---

## CLI Reference

| Option | Default | Description |
|--------|---------|-------------|
| `--query` | *(config defaults)* | Override with a single custom query |
| `--max-results` | `50` | Maximum web URLs to scrape |
| `--quality-mode` | `balanced` | `strict` or `balanced` |
| `--min-score` | *from mode* | Override minimum confidence score |
| `--facebook-list` | None | Path to a file containing Facebook page URLs |
| `--output` | `output/saudi_education_leads.csv` | Accepted leads CSV path |
| `--rejected-output` | `output/rejected_leads.csv` | Rejected leads CSV path |
| `--all-output` | `output/education_leads.csv` | All leads combined CSV path |

---

## Quality Modes

| Mode | Min Score | Saudi Requirement |
|------|-----------|-------------------|
| `balanced` (default) | 50 | Saudi keywords found anywhere on page |
| `strict` | 70 | +966 phone OR Riyadh/Jeddah/Dammam/KSA explicitly on page |

---

## Output CSV Columns

| Column | Description |
|--------|-------------|
| `company_name` | Institution name |
| `institution_type` | University / International School / Training Center / … |
| `country` | Always "Saudi Arabia" |
| `city` | Detected Saudi city |
| `website` | Root domain |
| `source_url` | Exact URL scraped |
| `source_platform` | Google Custom Search / Bing API / Facebook / Seed URL |
| `email` | Best email found (HR/recruitment preferred) |
| `phone` | E.164 format e.g. `+966512345678` |
| `whatsapp` | `https://wa.me/966512345678` if Saudi mobile detected |
| `linkedin_company_url` | LinkedIn company page (captured, not scraped) |
| `facebook_page_url` | Facebook business page URL |
| `careers_page_url` | Direct link to the institution's jobs/vacancies page |
| `contact_page_url` | Contact page URL |
| `decision_maker_name` | Named contact (Dean, Principal, HR Manager) if extractable |
| `decision_maker_role` | Their job title |
| `evidence_text` | First sentence containing an education keyword (≤300 chars) |
| `confidence_score` | 0–100 quality score |
| `rejection_reason` | Empty for accepted leads; reason for rejected ones |

Output files are **appended** on each run — duplicates are removed automatically, keeping the highest-scoring version.

---

## Scoring Breakdown (0–100)

| Signal | Points |
|--------|--------|
| Education keywords (university, school, faculty, …) | +30 |
| Hiring/vacancy keywords (recruitment, vacancies, apply, …) | +25 |
| Saudi relevance (location keywords or +966 phone) | +15 |
| Has email | +10 |
| Has phone or WhatsApp | +10 |
| Has LinkedIn company URL | +5 |
| Has Facebook page URL | +5 |
| Bonus: active careers/vacancies page found | +5 |
| Bonus: named decision-maker extracted | +5 |

---

## Target Institutions

| Type | Examples |
|------|---------|
| University / College | King Abdulaziz University, Effat University |
| Private University | Dar Al Hekma, Prince Sultan University |
| International School | British International School Riyadh, NAIS |
| Private School | Al-Rowad Schools, Manarat Schools |
| Language Center | Berlitz Saudi Arabia, British Council |
| Training Center | PwC Academy, Dale Carnegie Saudi Arabia |
| Vocational Institute | Technical and Vocational Training Corporation |
| Educational Group | GEMS Education, Misk Schools |
| E-learning Company | Noon Academy, Almentor |
| Education Recruitment Agency | Footprints Recruiting, Edvectus |

## Target Contacts

- University Presidents / Chancellors
- Deans and Associate Deans
- Academic Directors
- HR Managers and HR Directors
- Recruitment Managers
- School Principals / School Owners
- Training Managers
- Faculty Affairs Managers

---

## Facebook Pages File

Add public Facebook business page URLs (one per line) to `facebook_pages.txt`:

```
# Saudi education Facebook pages
https://www.facebook.com/KAUST
https://www.facebook.com/BritishSchoolRiyadh
```

---

## Compliance

- `robots.txt` is respected before every fetch
- No login walls or CAPTCHAs bypassed
- No personal data collected — only public business/institution info
- LinkedIn: company pages only — personal profiles are dropped
- Facebook: only URLs you explicitly provide in `facebook_pages.txt`
- Rate limiting: 3-second pause between requests (configurable in `config.py`)
