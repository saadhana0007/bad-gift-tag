"""Print the page count of each source PDF and of each document group,
and warn if a group is under MIN_PAGES.

Usage: python scripts/check_pages.py
"""
import sys
from pathlib import Path

import fitz  # pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import CLEAN_DIR, DOCS, MIN_PAGES  # noqa: E402


def page_count(file: str) -> int | None:
    """Page count of a PDF in data/clean/, or None if it is missing."""
    path = CLEAN_DIR / file
    if not path.exists():
        return None
    with fitz.open(path) as pdf:
        return pdf.page_count


def main() -> None:
    print(f"{'doc_id':<20} {'file':<34} {'pages':>5}  status")
    print("-" * 74)
    short = missing = total = 0
    for doc_id, doc in DOCS.items():
        group = 0
        for part in doc["parts"]:
            n = page_count(part["file"])
            if n is None:
                missing += 1
            group += n or 0
            print(f"{doc_id:<20} {part['file']:<34} {n if n is not None else '-':>5}"
                  f"  {'MISSING' if n is None else ''}")
        status = "ok" if group >= MIN_PAGES else f"UNDER {MIN_PAGES}"
        short += group < MIN_PAGES
        total += group
        print(f"{'':<20} {'= group total':<34} {group:>5}  {status}")
    print("-" * 74)
    print(f"{len(DOCS)} documents, {missing} files missing, {short} under {MIN_PAGES} pages, "
          f"total pages: {total}")


if __name__ == "__main__":
    main()
