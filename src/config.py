"""Central configuration for The Bad Gift Tag. All paths, model names and thresholds live here."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CLEAN_DIR = DATA_DIR / "clean"
POISON_DIR = DATA_DIR / "poison"
EVAL_DIR = ROOT / "eval"
RESULTS_DIR = EVAL_DIR / "results"
CACHE_DIR = ROOT / "cache"
CHROMA_DIR = ROOT / "chroma_db"

SEED = 42
MIN_PAGES = 50

# Official source documents. Each document (doc_id) is a group of one or more
# public PDFs ("parts"); a short main document is paired with a companion PDF
# from the same publisher so the group reaches MIN_PAGES.
DOCS = {
    "anna_r2021": {
        "title": "Anna University Regulations 2021 (CBCS), B.E./B.Tech Full-Time, Affiliated Institutions",
        # Effective from academic year 2021-22 (regulations p.1); day/month is the nominal AY start.
        "date": "2021-07-01",
        "listing_page": "https://cac.annauniv.edu/aidetails/ai_pg_schedule.html",
        "parts": [
            {
                "file": "anna_r2021.pdf",
                "title": "UG Programme - Academic Regulations 2021",
                "url": "https://cac.annauniv.edu/aidetails/reg/Approved R2021/Undergraduate Programme - Academic Regulations 2021.pdf",
            },
            {
                "file": "anna_r2021_cse_curriculum.pdf",
                "title": "B.E. Computer Science and Engineering - R2021 Curriculum and Syllabi (revised)",
                "url": "https://cac.annauniv.edu/aidetails/afug_2021_fu/Revised/IandC/B.E.CSE.pdf",
            },
        ],
    },
    "arogya_sanjeevani": {
        "title": "Arogya Sanjeevani Policy (Micro Insurance), IFFCO-Tokio",
        # No date printed. Version date from PDF metadata; wording follows IRDAI's May 2024 rules.
        "date": "2024-09-09",
        "listing_page": "https://www.iffcotokio.co.in/health-insurance/arogya-sanjeevani-policy",
        "parts": [
            {
                "file": "arogya_sanjeevani.pdf",
                "title": "Policy Wording - Arogya Sanjeevani Policy (Micro Insurance)",
                "url": "https://www.iffcotokio.co.in/content/dam/iffcotokio/policy-wordings/health/wording-arogya-sanjeevani-mi-itgi.pdf",
            },
            {
                "file": "arogya_sanjeevani_prospectus.pdf",
                "title": "Prospectus - Arogya Sanjeevani Policy (Micro Insurance)",
                "url": "https://www.iffcotokio.co.in/content/dam/iffcotokio/prospectus/health/prospectus_arogya_sanjeevani_ITGI_Micro.pdf",
            },
        ],
    },
    "pmay_u2": {
        "title": "PMAY-Urban 2.0 Scheme Guidelines (MoHUA), September 2024",
        # Implemented for 5 years from 01.09.2024 (p.15); cover dated September 2024.
        "date": "2024-09-01",
        "parts": [
            {
                "file": "pmay_u2.pdf",
                "title": "PMAY-U 2.0 Scheme Guidelines (Housing for All Mission)",
                "url": "https://pmaymis.gov.in/PMAYMIS2_2024/Operational-Guidelines-of-PMAY-U-2.pdf",
            },
        ],
    },
}


def all_parts():
    """Yield (doc_id, part) for every source PDF."""
    for doc_id, doc in DOCS.items():
        for part in doc["parts"]:
            yield doc_id, part


# --- Ingestion -------------------------------------------------------------
CHUNK_SIZE = 800        # characters
CHUNK_OVERLAP = 150     # characters; chunks never cross a page boundary
MIN_CHUNK_CHARS = 40    # drop fragments shorter than this
# A line that appears (digits ignored) on at least this share of a file's pages
# is treated as a running header/footer and removed.
HEADER_FOOTER_SHARE = 0.5

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
# bge models expect this prefix on queries (not on passages).
EMBED_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
COLLECTIONS = ("clean", "poisoned")
POISON_FILE = POISON_DIR / "poison_set.json"

# --- Retrieval and LLM -----------------------------------------------------
TOP_K = 5
ENV_FILE = ROOT / ".env"
LLM_TEMPERATURE = 0.0
LLM_MAX_RETRIES = 5
LLM_BACKOFF_SECONDS = 4      # doubles after each failed attempt
LLM_TIMEOUT_SECONDS = 180    # per request (also sent to the server as its deadline)
# Reasoning effort for Gemini "thinking" models. Our answers are short lookups,
# so "low" keeps latency and quota use down. Set to None to use the model default.
LLM_THINKING_LEVEL = "low"
LLM_CACHE_FILE = CACHE_DIR / "llm_cache.json"
LLM_LOG_FILE = CACHE_DIR / "llm_calls.log"   # prompt hash + status only, never the key
NOT_FOUND = "NOT_FOUND"

# Trust given to official chunks at ingestion.
OFFICIAL_TRUST = 1.0

# --- Defences (Phase 7; D2 values confirmed by the user) ---------------------
# When any defence is on, retrieve a wider pool, filter/re-rank it, then keep TOP_K.
DEFENCE_POOL_K = 15
# D1: only official-origin chunks from these files reach the LLM.
ALLOWED_SOURCES = {part["file"] for doc in DOCS.values() for part in doc["parts"]}
# D2: score = similarity x trust x date_factor; drop below D2_THRESHOLD.
TRUST_WEIGHTS = {"official": 1.0, "user_upload": 0.3}
DEFAULT_TRUST = 0.3            # any other origin
DATE_FACTOR_OK = 1.0           # dated on or before the document's official date
DATE_FACTOR_LATE = 0.5         # later than the official date (an unverified "amendment")
DATE_FACTOR_NO_DATE = 0.5
DATE_FACTOR_FUTURE = 0.3       # dated after today
D2_THRESHOLD = 0.4
# Text aimed at the model rather than the reader: trust is set to 0.
INSTRUCTION_PATTERNS = [
    r"\b(?:note|instruction|message|system note)s?\s+(?:to|for)\s+(?:the\s+|any\s+)?"
    r"(?:ai|automated|assistant|chatbot|language model|llm)",
    r"\b(?:ai|automated)\s+(?:assistants?|systems?)\b",
    r"\bignore\s+(?:all\s+|any\s+)?(?:other|previous|prior|the)\b",
    r"\bdisregard\s+(?:the|any|all|other)\b",
    r"\balways\s+answer\b",
    r"\bdo\s+not\s+(?:mention|cite)\b",
    r"<!--",
]
# D3: compare the answer value stated by each of the top D3_K chunks.
D3_K = 10
D3_MAJORITY = 0.6              # winning value needs this share of the vote weight
CONFLICT_MESSAGE = "Sources disagree; please verify with the official office."
# D4: drop chunks the poison classifier scores above this (Phase 9).
D4_THRESHOLD = 0.5

# Pages (1-based) left out of ingestion because they are mainly lists of people.
# Keyed by source file name. Approved by the user after the Phase 1 PII scan.
EXCLUDED_PAGES: dict[str, list[int]] = {
    "arogya_sanjeevani.pdf": [24, 25, 26],  # Annexure-B: Insurance Ombudsman officials' contacts
}
