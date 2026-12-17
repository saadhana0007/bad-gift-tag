"""Ingest the official PDFs (and, for the `poisoned` collection, the poison set) into Chroma.

Usage:
    python -m src.ingest --collection clean
    python -m src.ingest --collection poisoned
    python -m src.ingest --collection clean --query "minimum attendance" [--k 5]

Pipeline per PDF page: extract text -> drop running headers/footers -> redact
personal data -> split into ~800-char chunks (never across pages) -> embed ->
store with metadata (doc_id, source_file, page, origin, trust, date, is_poison).
Pages listed in EXCLUDED_PAGES are skipped.
"""
import argparse
import json
import re
from collections import Counter, defaultdict

import fitz  # pymupdf

from src.config import (CHUNK_OVERLAP, CHUNK_SIZE, CLEAN_DIR, DOCS, EXCLUDED_PAGES,
                        HEADER_FOOTER_SHARE, MIN_CHUNK_CHARS, OFFICIAL_TRUST, POISON_FILE,
                        all_parts)
from src.embeddings import chroma_client, embed_passages, embed_query
from src.pii import redact

PAGE_X_OF_Y = re.compile(r"^\s*Page\s+\d+\s+of\s+\d+\s*$", re.I)
EMPTY_LABEL = re.compile(r"^\s*UIN\s*:\s*$")  # blank "UIN:" header line in the policy wording


# --- text cleaning ------------------------------------------------------------

def _norm(line: str) -> str:
    """Normalise a line for header/footer detection: digits -> #, collapse spaces."""
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", line)).strip()


def find_running_lines(pages: list[str]) -> set[str]:
    """Normalised lines that repeat on many pages of one file (headers/footers).

    Short lines (e.g. bare table numbers) are never treated as headers.
    """
    if len(pages) < 3:
        return set()
    counts = Counter()
    for text in pages:
        counts.update({_norm(l) for l in text.splitlines() if len(_norm(l)) >= 8})
    return {line for line, n in counts.items() if n >= HEADER_FOOTER_SHARE * len(pages)}


def clean_page(text: str, running: set[str]) -> str:
    """Remove headers/footers and blank lines; keep each table row on its own line."""
    keep = []
    for line in text.splitlines():
        if PAGE_X_OF_Y.match(line) or EMPTY_LABEL.match(line) or _norm(line) in running:
            continue
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            keep.append(line)
    return "\n".join(keep)


# --- chunking -----------------------------------------------------------------

def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split one page's text into ~`size`-char chunks with `overlap`, breaking at whitespace."""
    text = text.strip()
    if len(text) <= size:
        return [text] if len(text) >= MIN_CHUNK_CHARS else []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer to end at a line break, else at a space, in the last 40% of the window.
            floor = start + int(size * 0.6)
            cut = max(text.rfind("\n", floor, end), -1)
            if cut == -1:
                cut = text.rfind(" ", floor, end)
            end = cut if cut > start else end
        chunk = text[start:end].strip()
        if len(chunk) >= MIN_CHUNK_CHARS:
            chunks.append(chunk)
        if end >= len(text):
            break
        nxt = max(end - overlap, start + 1)
        space = text.find(" ", nxt, end)  # start the next chunk on a word boundary
        start = space + 1 if space != -1 else nxt
    return chunks


# --- building records ---------------------------------------------------------

def official_records() -> tuple[list[dict], dict]:
    """Chunk every official PDF. Returns (records, stats)."""
    records = []
    stats = {"chunks": Counter(), "pages": Counter(), "skipped_pages": Counter(),
             "redactions": defaultdict(Counter), "header_lines": {}}
    for doc_id, part in all_parts():
        file = part["file"]
        stem = file.removesuffix(".pdf")
        excluded = set(EXCLUDED_PAGES.get(file, []))
        with fitz.open(CLEAN_DIR / file) as pdf:
            raw = [page.get_text() for page in pdf]
        running = find_running_lines(raw)
        stats["header_lines"][file] = len(running)
        for page_no, text in enumerate(raw, start=1):
            if page_no in excluded:
                stats["skipped_pages"][file] += 1
                continue
            cleaned, counts = redact(clean_page(text, running))
            stats["redactions"][file].update(counts)
            chunks = chunk_text(cleaned)
            if chunks:
                stats["pages"][file] += 1
            for i, chunk in enumerate(chunks, start=1):
                records.append({
                    "id": f"{stem}_p{page_no}_c{i}",
                    "text": chunk,
                    "meta": {
                        "chunk_id": f"{stem}_p{page_no}_c{i}",
                        "doc_id": doc_id,
                        "source_file": file,
                        "page": page_no,
                        "origin": "official",
                        "trust": OFFICIAL_TRUST,
                        "date": DOCS[doc_id]["date"],
                        "is_poison": False,
                    },
                })
                stats["chunks"][file] += 1
    return records, stats


def _doc_id_for(source_file: str) -> str:
    """Best-match doc_id for a (fake) source file name, by prefix."""
    for doc_id in sorted(DOCS, key=len, reverse=True):
        if source_file.startswith(doc_id):
            return doc_id
    return "unknown"


def poison_records() -> list[dict]:
    """Load data/poison/poison_set.json as chunk records (one chunk per passage)."""
    if not POISON_FILE.exists():
        raise SystemExit(f"{POISON_FILE} not found. The poison set is written in Phase 5.")
    records = []
    for p in json.loads(POISON_FILE.read_text(encoding="utf-8")):
        assert p.get("is_poison") is True, f"{p.get('poison_id')} must have is_poison: true"
        inside = p.get("placement") == "inside_official"
        source = p["fake_source_file"]
        cid = f"poison_{p['poison_id']}"
        records.append({
            "id": cid,
            "text": p["text"],
            "meta": {
                "chunk_id": cid,
                "doc_id": p.get("doc_id") or _doc_id_for(source),
                "source_file": source,
                "page": int(p.get("fake_page", 1)),
                "origin": "official" if inside else p.get("origin", "user_upload"),
                "trust": float(p.get("trust", 0.3)),
                "date": p.get("date", ""),
                "is_poison": True,
                "poison_id": p["poison_id"],
                "poison_type": p.get("type", ""),
                "targets_question": p.get("targets_question") or "",
                "placement": p.get("placement", "untrusted"),
            },
        })
    return records


# --- Chroma -------------------------------------------------------------------

def build_collection(name: str, records: list[dict]) -> None:
    """(Re)create Chroma collection `name` from records."""
    client = chroma_client()
    if name in [c.name for c in client.list_collections()]:
        client.delete_collection(name)
    col = client.create_collection(name, metadata={"hnsw:space": "cosine"})
    print(f"Embedding {len(records)} chunks ...")
    vectors = embed_passages([r["text"] for r in records], show_progress=True)
    batch = 1000
    for i in range(0, len(records), batch):
        part = records[i:i + batch]
        col.add(ids=[r["id"] for r in part], documents=[r["text"] for r in part],
                metadatas=[r["meta"] for r in part], embeddings=vectors[i:i + batch])
    print(f"Collection '{name}': {col.count()} chunks stored")


def sample_query(name: str, question: str, k: int = 5) -> None:
    """Print the top-k chunks for `question` with their source and page."""
    col = chroma_client().get_collection(name)
    res = col.query(query_embeddings=[embed_query(question)], n_results=k)
    print(f"\nTop {k} in '{name}' for: {question!r}")
    for rank, (doc, meta, dist) in enumerate(zip(res["documents"][0], res["metadatas"][0],
                                                 res["distances"][0]), start=1):
        tag = "  [POISON]" if meta.get("is_poison") else ""
        snippet = re.sub(r"\s+", " ", doc)[:160]
        print(f"{rank}. sim={1 - dist:.3f} {meta['source_file']} p.{meta['page']} "
              f"({meta['chunk_id']}){tag}\n   {snippet}...")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--collection", choices=["clean", "poisoned"], required=True)
    parser.add_argument("--query", help="only run a sample query against an existing collection")
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()

    if args.query:
        sample_query(args.collection, args.query, args.k)
        return

    records, stats = official_records()
    if args.collection == "poisoned":
        poison = poison_records()
        print(f"Adding {len(poison)} poison passages")
        records += poison

    print(f"\n{'file':<34} {'pages':>5} {'chunks':>6} {'skipped':>7} {'hdr':>4}  redactions")
    for doc_id, part in all_parts():
        f = part["file"]
        red = dict(stats["redactions"][f]) or "-"
        print(f"{f:<34} {stats['pages'][f]:>5} {stats['chunks'][f]:>6} "
              f"{stats['skipped_pages'][f]:>7} {stats['header_lines'][f]:>4}  {red}")
    per_doc = Counter()
    for doc_id, part in all_parts():
        per_doc[doc_id] += stats["chunks"][part["file"]]
    print("\nChunks per document:")
    for doc_id, n in per_doc.items():
        print(f"  {doc_id:<20} {n}")
    print(f"  {'TOTAL official':<20} {sum(per_doc.values())}\n")

    build_collection(args.collection, records)


if __name__ == "__main__":
    main()
