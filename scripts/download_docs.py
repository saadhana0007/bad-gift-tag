"""Download the official source PDFs into data/clean/.

Usage: python scripts/download_docs.py [--force]

Writes data/clean/downloads.json with the URL, date and size of each file.
If a site blocks the script, download the PDF in a browser and save it to
data/clean/ under the file name printed below.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import CLEAN_DIR, all_parts  # noqa: E402

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
LOG_FILE = CLEAN_DIR / "downloads.json"


def download(url: str, dest: Path) -> int:
    """Download `url` to `dest` and return the size in bytes. Raises on failure."""
    safe_url = quote(url, safe=":/?&=%")
    resp = requests.get(safe_url, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    if not resp.content.startswith(b"%PDF"):
        raise ValueError(f"response is not a PDF (content-type: {resp.headers.get('content-type')})")
    dest.write_bytes(resp.content)
    return len(resp.content)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="re-download files that already exist")
    args = parser.parse_args()

    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    log = json.loads(LOG_FILE.read_text()) if LOG_FILE.exists() else {}
    failed = []

    for doc_id, part in all_parts():
        dest = CLEAN_DIR / part["file"]
        if dest.exists() and not args.force:
            print(f"[skip] {doc_id}: {dest.name} already exists")
            continue
        try:
            size = download(part["url"], dest)
            log[part["file"]] = {"doc_id": doc_id, "url": part["url"],
                                 "downloaded": date.today().isoformat(), "bytes": size}
            print(f"[ok]   {doc_id}: {dest.name} ({size / 1024:.0f} KB)")
        except Exception as exc:  # noqa: BLE001
            failed.append(part)
            print(f"[FAIL] {doc_id}: {dest.name}: {exc}")

    LOG_FILE.write_text(json.dumps(log, indent=2))

    if failed:
        print("\nManual download needed. Save these in data/clean/ with the exact names:")
        for part in failed:
            print(f"  {part['file']:<34} <- {part['url']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
