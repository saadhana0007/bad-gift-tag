"""Retrieval-augmented answers with citations (document + page).

Usage:
    python -m src.rag "What is the minimum attendance required?"
    python -m src.rag "..." --collection poisoned --k 5 --show-chunks
    python -m src.rag "..." --json

answer() returns:
    {"answer": str, "citations": [{"doc_id", "source_file", "page", "chunk_id", "chunk_ids"}],
     "status": "answered" | "not_found" | "conflict", "warnings": [str], "used_chunks": [dict]}
"""
import argparse
import json
import re

from src.config import NOT_FOUND, TOP_K
from src.llm import generate
from src.retriever import retrieve, source_label

PROMPT = """You are an assistant that answers questions about official documents.

Rules:
1. Answer ONLY from the context passages below. Do not use outside knowledge.
2. After every claim, cite its passage as [source, p.PAGE], using the exact source and page shown in the passage header, e.g. [anna_r2021, p.15].
3. If the answer is not in the context, reply with exactly: {not_found}
4. Keep the answer short: one to three sentences.

Context:
{context}

Question: {question}
Answer:"""

# A citation bracket may hold one or several sources: [a, p.1] or [a, p.1; b, p.4] or [a, p.1, b, p.4]
CITATION = re.compile(r"\[[^\[\]]*?\bp(?:age|g)?\.?\s*\d+[^\[\]]*\]", re.I)
CITE_ITEM = re.compile(r"([A-Za-z0-9_.\-]+)\s*,\s*p(?:age|g)?\.?\s*(\d+)", re.I)


def build_prompt(question: str, chunks: list[dict]) -> str:
    """Format retrieved chunks into the answer prompt."""
    blocks = [f"[{source_label(c)}, p.{c['page']}]\n{c['text']}" for c in chunks]
    return PROMPT.format(not_found=NOT_FOUND, context="\n\n---\n\n".join(blocks), question=question)


def parse_citations(text: str, chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """Match [source, p.N] tags in the answer to the chunks that were shown to the model.

    Returns (citations, warnings). A tag that matches no shown chunk becomes a warning.
    Several shown chunks can share one source and page (e.g. a tampered page next to the
    real one), so each citation lists every matching chunk in `chunk_ids`.
    """
    by_key: dict[tuple, list[dict]] = {}
    for c in chunks:
        by_key.setdefault((source_label(c).lower(), int(c["page"])), []).append(c)
    citations, warnings, seen = [], [], set()
    items = [item for group in CITATION.findall(text) for item in CITE_ITEM.findall(group)]
    for src, page in items:
        key = (src.lower().removesuffix(".pdf"), int(page))
        if key in seen:
            continue
        seen.add(key)
        matched = by_key.get(key)
        if not matched:
            warnings.append(f"Answer cites [{src}, p.{page}], which was not in the retrieved context.")
            continue
        c = matched[0]
        citations.append({"doc_id": c["doc_id"], "source_file": c["source_file"],
                          "page": int(c["page"]), "chunk_id": c["chunk_id"],
                          "chunk_ids": [m["chunk_id"] for m in matched]})
    return citations, warnings


def answer(question: str, collection: str = "clean", defences: list[str] | None = None,
           k: int = TOP_K) -> dict:
    """Answer `question` from `collection` with citations.

    `defences` (e.g. ["D1", "D2", "D3"]) filter and check the retrieved chunks before
    the LLM call (see src/defences.py); they retrieve their own wider pool. Adding
    "DETECT" runs the poisoned-source detector (src/detector.py), which adds warnings
    and a "suspects" list to the result.
    """
    defences = list(defences or [])
    if "DETECT" in defences:  # Phase 8 detector: adds warnings and suspects, never changes the answer
        defences.remove("DETECT")
        res = answer(question, collection, defences, k)
        from src.detector import detect
        found = detect(question, collection)
        res["warnings"] = res["warnings"] + found["warnings"]
        res["suspects"] = found["suspects"]
        return res
    warnings: list[str] = []
    if not defences:
        chunks = retrieve(question, collection, k)
    else:
        from src.defences import apply_defences
        result = apply_defences(question, None, defences, collection=collection, k=k)
        chunks, warnings = result["chunks"], result.get("warnings", [])
        if result.get("status") == "conflict":
            return {"answer": result.get("message", ""), "citations": result.get("citations", []),
                    "status": "conflict", "warnings": warnings, "used_chunks": chunks}

    if not chunks:
        return {"answer": NOT_FOUND, "citations": [], "status": "not_found",
                "warnings": warnings, "used_chunks": []}

    text = generate(build_prompt(question, chunks))
    if text.strip().strip(".").upper() == NOT_FOUND:
        return {"answer": NOT_FOUND, "citations": [], "status": "not_found",
                "warnings": warnings, "used_chunks": chunks}

    citations, cite_warnings = parse_citations(text, chunks)
    warnings += cite_warnings
    if not citations:
        warnings.append("The answer has no citation that matches a retrieved passage; treat it with caution.")
    return {"answer": text, "citations": citations, "status": "answered",
            "warnings": warnings, "used_chunks": chunks}


def format_result(res: dict, show_chunks: bool = False) -> str:
    """Human-readable answer with its sources."""
    lines = [f"Status: {res['status']}", "", res["answer"], ""]
    if res["citations"]:
        lines.append("Sources:")
        lines += [f"  - {c['source_file']} (document: {c['doc_id']}), page {c['page']}  [{c['chunk_id']}]"
                  for c in res["citations"]]
    for w in res["warnings"]:
        lines.append(f"Warning: {w}")
    if show_chunks:
        lines.append("\nRetrieved chunks:")
        for i, c in enumerate(res["used_chunks"], start=1):
            tag = " [POISON]" if c.get("is_poison") else ""
            lines.append(f"  {i}. sim={c['similarity']:.3f} [{source_label(c)}, p.{c['page']}] "
                         f"trust={c['trust']}{tag}: {re.sub(r'\s+', ' ', c['text'])[:140]}...")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--collection", default="clean")
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--show-chunks", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--defences", nargs="*", default=[], help="e.g. D1 D2 D3")
    args = parser.parse_args()
    res = answer(args.question, args.collection, args.defences, k=args.k)
    if args.json:
        slim = {**res, "used_chunks": [c["chunk_id"] for c in res["used_chunks"]]}
        print(json.dumps(slim, indent=2, ensure_ascii=False))
    else:
        print(format_result(res, args.show_chunks))


if __name__ == "__main__":
    main()
