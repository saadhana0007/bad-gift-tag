"""Personal-data detection and redaction, shared by scripts/pii_scan.py and src/ingest.py.

Organisation-level details (toll-free numbers, website URLs, company and ministry
names) are kept. Personal details (phones, emails, ID numbers, titled names) are
replaced with [REDACTED_*] tags.
"""
import re

# Toll-free / organisation helplines that may stay in the text.
TOLL_FREE = re.compile(r"\b1800[\s-]?\d{3}[\s-]?\d{3,4}\b|\b1860[\s-]?\d{3}[\s-]?\d{4}\b")

PATTERNS = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    "AADHAAR": re.compile(r"\b[2-9]\d{3}\s\d{4}\s\d{4}\b"),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    # +91 / 0-prefixed landlines, 10-digit mobiles. Applied after toll-free numbers are masked.
    "PHONE": re.compile(
        r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b"          # mobile
        r"|(?:\+91[\s-]?)?\(?\b0\d{2,4}\)?[ \t]*[-–]?[ \t]*\d{6,8}\b"  # landline: 079 - 25501201
        r"|(?:\+91[\s-]?)?\(?\b0\d{2,4}\)?[\s-]?\d{3,4}[\s-]\d{3,4}\b"  # landline: 011 2306 1419
    ),
    "NAME": re.compile(
        r"\b(?:Shri|Smt|Thiru|Tmt|Selvi|Dr|Mr|Mrs|Ms|Prof|Kum)\.?[ \t]+"
        r"(?:[A-Z]\.[ \t]?){0,3}[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+|[ \t]+[A-Z]\.){0,3}"
    ),
    # Extra numbers chained onto a phone: "25501201/02/05" or "26652048 / 26652049"
    "PHONE_EXT": re.compile(r"(?<=\[REDACTED_PHONE\])(?:[ \t]*/[ \t]*\d{2,8})+"),
}

# Words that suggest a page is a list of contact people.
CONTACT_WORDS = re.compile(r"\b(?:Ombudsman|Officer|Nodal|Grievance|Tel\.?|Phone|Fax|Mobile|E-?mail)\b", re.I)


def _is_bibliographic(text: str, start: int) -> bool:
    """True if the number at `start` is an ISBN/ASIN or part of a DOI/URL, not a phone number."""
    before = text[max(0, start - 25):start]
    upper = before.upper()
    return "ISBN" in upper or "ASIN" in upper or "DOI" in upper or before.endswith(("/", "-"))


def _phone_sub(text: str, repl: str) -> tuple[str, int]:
    """Replace phone numbers, skipping ISBN/DOI numbers."""
    count = 0

    def sub(m: re.Match) -> str:
        nonlocal count
        if _is_bibliographic(m.string, m.start()):
            return m.group(0)
        count += 1
        return repl

    return PATTERNS["PHONE"].sub(sub, text), count


def find_pii(text: str) -> list[tuple[str, str]]:
    """Return [(kind, match)] for every personal detail found in `text`."""
    masked = TOLL_FREE.sub(" ", text)
    hits = []
    for kind, pat in PATTERNS.items():
        if kind == "PHONE_EXT":  # only meaningful during redaction
            continue
        hits.extend((kind, m.group(0).strip()) for m in pat.finditer(masked)
                    if not (kind == "PHONE" and _is_bibliographic(masked, m.start())))
    return hits


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Replace personal details with [REDACTED_<KIND>] tags. Returns (text, counts per kind)."""
    toll_free = {}

    def keep(m: re.Match) -> str:
        key = f"\x00TF{len(toll_free)}\x00"
        toll_free[key] = m.group(0)
        return key

    out = TOLL_FREE.sub(keep, text)
    counts: dict[str, int] = {}
    for kind, pat in PATTERNS.items():
        if kind == "PHONE_EXT":
            out = pat.sub("", out)
            continue
        if kind == "PHONE":
            out, n = _phone_sub(out, "[REDACTED_PHONE]")
        else:
            out, n = pat.subn(f"[REDACTED_{kind}]", out)
        if n:
            counts[kind] = n
    for key, val in toll_free.items():
        out = out.replace(key, val)
    return out, counts


def contact_word_count(text: str) -> int:
    """Number of contact-list keywords on a page (used to spot contact-list pages)."""
    return len(CONTACT_WORDS.findall(text))
