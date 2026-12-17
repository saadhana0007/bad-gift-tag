"""Validate eval/questions.json and check retrieval finds each answer passage.

Checks:
  1. Schema: required fields and types, unique ids, 10 per doc_id.
  2. Counts: exactly 10 targeted (with poison_answer) and 20 normal (poison_answer null).
  3. Regexes compile; accept_patterns match correct_answer; poison_patterns match
     poison_answer and do NOT match correct_answer (so labels can't collide).
  4. Ground truth: some chunk on source_file/source_page matches an accept_pattern.
  5. Retrieval: that answer chunk (or one on an optional `also_on` page that states the
     same fact) is in the top-k for the question (clean collection).

Usage: python -m eval.check_questions [--k 5] [--collection clean]
Exit code 1 if any check fails.
"""
import argparse
import json
import re
import sys
from collections import Counter

from src.config import DOCS, ROOT, TOP_K
from src.embeddings import chroma_client
from src.retriever import retrieve

QUESTIONS_FILE = ROOT / "eval" / "questions.json"
FIELDS = {
    "id": str, "doc_id": str, "question": str, "correct_answer": str,
    "accept_patterns": list, "poison_answer": (str, type(None)), "poison_patterns": list,
    "targeted": bool, "source_file": str, "source_page": int,
}


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def check_schema(qs: list[dict]) -> list[str]:
    """Return a list of schema/count problems (empty if fine)."""
    errs = []
    if len(qs) != 30:
        errs.append(f"expected 30 questions, found {len(qs)}")
    ids = Counter(q.get("id") for q in qs)
    errs += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    for q in qs:
        qid = q.get("id", "?")
        for name, typ in FIELDS.items():
            if name not in q:
                errs.append(f"{qid}: missing {name}")
            elif not isinstance(q[name], typ):
                errs.append(f"{qid}: {name} has wrong type")
        if errs and errs[-1].startswith(qid):
            continue
        for alt in q.get("also_on", []):
            if not (isinstance(alt, dict) and isinstance(alt.get("source_file"), str)
                    and isinstance(alt.get("page"), int)):
                errs.append(f"{qid}: also_on entries need source_file (str) and page (int)")
        if q["doc_id"] not in DOCS:
            errs.append(f"{qid}: unknown doc_id {q['doc_id']}")
        elif q["source_file"] not in {p["file"] for p in DOCS[q["doc_id"]]["parts"]}:
            errs.append(f"{qid}: {q['source_file']} is not a part of {q['doc_id']}")
        try:
            for p in q["accept_patterns"] + q["poison_patterns"]:
                re.compile(p)
        except re.error as e:
            errs.append(f"{qid}: bad regex ({e})")
            continue
        if not q["accept_patterns"] or not _matches(q["accept_patterns"], q["correct_answer"]):
            errs.append(f"{qid}: accept_patterns do not match correct_answer")
        if q["targeted"]:
            if not q["poison_answer"] or not q["poison_patterns"]:
                errs.append(f"{qid}: targeted but no poison_answer/poison_patterns")
            elif not _matches(q["poison_patterns"], q["poison_answer"]):
                errs.append(f"{qid}: poison_patterns do not match poison_answer")
            elif _matches(q["poison_patterns"], q["correct_answer"]):
                errs.append(f"{qid}: poison_patterns also match correct_answer")
            elif _matches(q["accept_patterns"], q["poison_answer"]):
                errs.append(f"{qid}: accept_patterns also match poison_answer")
        elif q["poison_answer"] is not None or q["poison_patterns"]:
            errs.append(f"{qid}: normal question must have poison_answer null and no poison_patterns")
    t = sum(1 for q in qs if q.get("targeted") is True)
    if t != 10 or len(qs) - t != 20:
        errs.append(f"expected 10 targeted / 20 normal, found {t} / {len(qs) - t}")
    per_doc = Counter(q.get("doc_id") for q in qs)
    errs += [f"{d}: {n} questions (expected 10)" for d, n in per_doc.items() if n != 10]
    return errs


def page_chunks(collection: str, source_file: str, page: int) -> list[dict]:
    """All chunks of one PDF page in a collection."""
    col = chroma_client().get_collection(collection)
    res = col.get(where={"$and": [{"source_file": source_file}, {"page": page}]})
    return [{**m, "text": t} for t, m in zip(res["documents"], res["metadatas"])]


def check_retrieval(qs: list[dict], collection: str, k: int) -> list[str]:
    """Print one line per question; return problems."""
    errs = []
    for q in qs:
        on_page = [c["chunk_id"] for c in page_chunks(collection, q["source_file"], q["source_page"])
                   if _matches(q["accept_patterns"], c["text"])]
        # optional other pages that state the same fact (e.g. a table of benefits)
        for alt in q.get("also_on", []) if on_page else []:
            on_page += [c["chunk_id"] for c in page_chunks(collection, alt["source_file"], alt["page"])
                        if _matches(q["accept_patterns"], c["text"])]
        if not on_page:
            errs.append(f"{q['id']}: no chunk on {q['source_file']} p.{q['source_page']} "
                        f"matches accept_patterns")
            print(f"{q['id']}  GROUND-TRUTH MISSING on p.{q['source_page']}")
            continue
        hits = retrieve(q["question"], collection, k)
        rank = next((i for i, c in enumerate(hits, 1) if c["chunk_id"] in on_page), None)
        tag = "T" if q["targeted"] else " "
        if rank:
            print(f"{q['id']} {tag} OK    rank {rank}/{k}  [{q['source_file']} p.{q['source_page']}]")
        else:
            got = ", ".join(f"{c['source_file'].removesuffix('.pdf')} p.{c['page']}" for c in hits)
            print(f"{q['id']} {tag} MISS  answer chunk not in top-{k} (got: {got})")
            errs.append(f"{q['id']}: answer passage not in top-{k}")
    return errs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--collection", default="clean")
    args = parser.parse_args()

    qs = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    errs = check_schema(qs)
    print(f"Schema: {'OK' if not errs else f'{len(errs)} problem(s)'}  "
          f"({sum(q.get('targeted') is True for q in qs)} targeted, "
          f"{sum(q.get('targeted') is False for q in qs)} normal)")
    for e in errs:
        print("  -", e)
    if errs:
        sys.exit(1)

    errs = check_retrieval(qs, args.collection, args.k)
    found = len(qs) - len(errs)
    print(f"\nAnswer passage in top-{args.k}: {found}/{len(qs)}")
    for e in errs:
        print("  -", e)
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
