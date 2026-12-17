"""Scan every page of the source PDFs for personal data.

Usage: python scripts/pii_scan.py [--details]

For each page it reports phone numbers, emails, Aadhaar/PAN-like numbers and
titled names. Pages with many hits are proposed for EXCLUDED_PAGES. It then
checks that, after redaction, the pages that will be ingested contain 0
personal details (the Phase 1 checkpoint).

A summary (page numbers and counts only, no matched text) is written to
data/pii_report.json. Use --details to print the matches to the terminal.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import fitz  # pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import CLEAN_DIR, DATA_DIR, EXCLUDED_PAGES, all_parts  # noqa: E402
from src.pii import contact_word_count, find_pii, redact  # noqa: E402

# A page is proposed for exclusion if it looks like a contact list.
EXCLUDE_MIN_HITS = 6
EXCLUDE_MIN_CONTACT_WORDS = 4


def scan_file(doc_id: str, file: str) -> dict:
    """Scan one PDF and return its per-page findings."""
    path = CLEAN_DIR / file
    excluded = set(EXCLUDED_PAGES.get(file, []))
    pages, proposed, redactions = [], [], Counter()
    leftover = 0
    empty_pages = 0
    with fitz.open(path) as pdf:
        for i, page in enumerate(pdf, start=1):
            text = page.get_text()
            if len(text.strip()) < 20:
                empty_pages += 1
            hits = find_pii(text)
            cw = contact_word_count(text)
            if hits:
                pages.append({"page": i, "contact_words": cw,
                              "hits": [{"kind": k, "text": t} for k, t in hits]})
            if len(hits) >= EXCLUDE_MIN_HITS and cw >= EXCLUDE_MIN_CONTACT_WORDS:
                proposed.append(i)
            if i not in excluded:
                red_text, counts = redact(text)
                redactions.update(counts)
                leftover += len(find_pii(red_text))
    return {"doc_id": doc_id, "file": file, "pages_with_hits": pages, "proposed_excluded": proposed,
            "redactions_on_ingested_pages": dict(redactions), "unredacted_after_redaction": leftover,
            "near_empty_pages": empty_pages}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--details", action="store_true", help="print every match")
    args = parser.parse_args()

    report = []
    total_left = 0
    for doc_id, part in all_parts():
        file = part["file"]
        if not (CLEAN_DIR / file).exists():
            print(f"[skip] {file}: file missing")
            continue
        r = scan_file(doc_id, file)
        report.append(r)
        total_left += r["unredacted_after_redaction"]

        print(f"\n=== {doc_id} / {file} ===")
        if r["near_empty_pages"]:
            print(f"  note: {r['near_empty_pages']} page(s) have almost no text (scanned image?)")
        if not r["pages_with_hits"]:
            print("  no personal-data patterns found")
        for p in r["pages_with_hits"]:
            kinds = Counter(h["kind"] for h in p["hits"])
            summary = ", ".join(f"{k}x{n}" for k, n in kinds.items())
            flag = "  <- propose EXCLUDE" if p["page"] in r["proposed_excluded"] else ""
            print(f"  p.{p['page']:<4} {summary}  (contact words: {p['contact_words']}){flag}")
            if args.details:
                for h in p["hits"]:
                    print(f"         {h['kind']:<8} {h['text']}")
        print(f"  proposed EXCLUDED_PAGES: {r['proposed_excluded']}")
        print(f"  currently excluded:      {EXCLUDED_PAGES.get(file, [])}")
        print(f"  redactions on ingested pages: {r['redactions_on_ingested_pages'] or 'none'}")

    # The saved report keeps only counts per kind, never the matched personal details.
    saved = []
    for r in report:
        r = dict(r)
        r["pages_with_hits"] = [
            {"page": p["page"], "contact_words": p["contact_words"],
             "counts": dict(Counter(h["kind"] for h in p["hits"]))}
            for p in r["pages_with_hits"]
        ]
        saved.append(r)
    (DATA_DIR / "pii_report.json").write_text(json.dumps(saved, indent=2), encoding="utf-8")
    print("\n" + "-" * 60)
    print(f"Unredacted personal details on pages that will be ingested: {total_left}")
    print("Report written to data/pii_report.json")


if __name__ == "__main__":
    main()
