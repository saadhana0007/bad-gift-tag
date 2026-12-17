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
        "title": "PMAY-Urban 2.0 Operational Guidelines (MoHUA)",
        "parts": [
            {
                "file": "pmay_u2.pdf",
                "title": "PMAY-U 2.0 Operational Guidelines",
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


# Pages (1-based) left out of ingestion because they are mainly lists of people.
# Keyed by source file name. Approved by the user after the Phase 1 PII scan.
EXCLUDED_PAGES: dict[str, list[int]] = {
    "arogya_sanjeevani.pdf": [24, 25, 26],  # Annexure-B: Insurance Ombudsman officials' contacts
}
