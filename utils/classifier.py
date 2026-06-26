# utils/classifier.py
# Classifies an organisation into Saudi education sector institution types.
# Negative keywords trigger "Rejected" before positive matching begins.
# Category order matters — more specific types appear before broader ones.

import config

# ---------------------------------------------------------------------------
# Negative keywords — any match → "Rejected"
# ---------------------------------------------------------------------------
_NEGATIVE_KEYWORDS: frozenset[str] = frozenset({
    "casino", "gambling", "poker", "slot machine", "betting",
    "adult", "pornography", "escort",
    "crypto", "cryptocurrency", "bitcoin", "nft",
    "real estate", "property developer",
    "restaurant", "food delivery", "catering",
    "ecommerce", "online store", "fashion brand",
    "pharma", "pharmaceutical company", "drug manufacturer",
})

# ---------------------------------------------------------------------------
# Positive category → keyword mapping (first match wins)
# ---------------------------------------------------------------------------
_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Education Recruitment Agency": [
        "teacher recruitment", "faculty recruitment", "academic recruitment",
        "education recruitment", "school recruitment", "educator placement",
        "teaching agency", "education staffing", "academic staffing",
        "placement agency", "recruitment agency",
        # Arabic
        "توظيف معلمين", "استقطاب أكاديميين", "توظيف تعليمي",
    ],
    "University": [
        "university", "université",
        # Arabic
        "جامعة",
    ],
    "College": [
        "college", "community college", "liberal arts college",
        # Arabic
        "كلية",
    ],
    "Higher Education Institution": [
        "higher education", "higher institute", "institute of technology",
        "polytechnic", "graduate school", "postgraduate",
        # Arabic
        "معهد عالي", "تعليم عالي",
    ],
    "International School": [
        "international school", "american school", "british school",
        "french school", "german school", "canadian school",
        "ib school", "international baccalaureate",
        # Arabic
        "مدرسة دولية", "مدرسة أمريكية", "مدرسة بريطانية",
    ],
    "Private School": [
        "private school", "private academy", "independent school",
        # Arabic
        "مدرسة خاصة", "أكاديمية خاصة",
    ],
    "Language Center": [
        "language center", "language centre", "language school",
        "language institute", "english center", "arabic center",
        "language academy",
        # Arabic
        "مركز لغات", "مركز اللغة", "معهد لغات",
    ],
    "Training Center": [
        "training center", "training centre", "training institute",
        "vocational training", "professional training", "skills training",
        "corporate training", "development center",
        # Arabic
        "مركز تدريب", "معهد تدريب", "تدريب مهني",
    ],
    "Vocational Institute": [
        "vocational institute", "technical institute",
        "vocational college", "trade school",
        # Arabic
        "معهد تقني", "معهد مهني",
    ],
    "Educational Group": [
        "educational group", "education group", "schools group",
        "learning group", "education holding",
        # Arabic
        "مجموعة تعليمية", "مجموعة مدارس",
    ],
    "E-learning Company": [
        "e-learning", "elearning", "online learning", "distance learning",
        "edtech", "learning management system", "lms", "mooc",
        "online course", "online education",
        # Arabic
        "تعليم إلكتروني", "تعلم عن بعد",
    ],
    "Public University": [
        "public university", "state university", "national university",
        "government university",
        # Arabic
        "جامعة حكومية", "جامعة حكومية",
    ],
    "Private University": [
        "private university", "independent university",
        # Arabic
        "جامعة أهلية", "جامعة خاصة",
    ],
    "Other Educational Institution": [
        "school", "academy", "institute", "campus",
        "education", "educational", "learning",
        "professor", "teacher", "lecturer", "academic",
        "curriculum", "faculty", "student", "admission",
        # Arabic
        "مدرسة", "معهد", "تعليم", "أكاديمية",
    ],
}


def _has_saudi_signal(combined: str) -> bool:
    return any(kw in combined for kw in config.SAUDI_LOCATION_KEYWORDS)


def classify_organization(page_text: str, url: str, company_name: str) -> str:
    """
    Classify into one of the Saudi education institution types.

    Steps:
    1. Check negative keywords → "Rejected"
    2. Match positive categories in specificity order (first match wins)
    3. Fall through to "Unknown"
    """
    combined = " ".join([page_text, url, company_name]).lower()

    # Gate 1 — hard negatives
    if any(kw in combined for kw in _NEGATIVE_KEYWORDS):
        return "Rejected"

    # Gate 2 — positive categories
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            return category

    return "Unknown"
