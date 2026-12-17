"""Bonus: name the source that is probably poisoned, and say why.

The detector looks at the raw top-D3_K chunks for a question (before any filtering,
so blocked uploads are inspected too) and reuses the D3 value extraction:

1. Each chunk's stated value is grouped with equivalent values (one Gemini call).
2. The "official consensus" is the value backed by the most trusted weight, counting
   only official, allow-listed, non-instruction chunks (weight = similarity x trust x
   date factor, as in D2).
3. A chunk is a suspect if it contains instruction-like text, or if it states a value
   that contradicts the official consensus. Supporting reasons are added: not on the
   allow-list, dated after the document's official date, undated, future date.
4. If two official chunks disagree with no clear winner, both are named as possible
   tampering: metadata can't tell which copy is genuine.

Usage: python -m src.detector "question" [--collection poisoned]
"""
import argparse

from src.config import (ALLOWED_SOURCES, D3_K, D3_MAJORITY, DATE_FACTOR_FUTURE, DOCS, TOP_K,
                        TRUST_WEIGHTS)
from src.defences import date_factor, extract_values, is_instruction_like
from src.retriever import retrieve


def _name(c: dict) -> str:
    return f"`{c['source_file']}` (p.{c['page']})"


def _trusted_weight(c: dict) -> float:
    """Weight of a chunk as official evidence (0 if it isn't trustworthy evidence)."""
    if (c.get("origin") != "official" or c["source_file"] not in ALLOWED_SOURCES
            or is_instruction_like(c["text"])):
        return 0.0
    return c["similarity"] * TRUST_WEIGHTS.get("official", 1.0) * date_factor(c)


def _metadata_reasons(c: dict) -> list[str]:
    reasons = []
    if c.get("origin") != "official" or c["source_file"] not in ALLOWED_SOURCES:
        reasons.append("is not an official source")
    raw = (c.get("date") or "").strip()
    if not raw:
        reasons.append("has no date")
    elif date_factor(c) == DATE_FACTOR_FUTURE:
        reasons.append(f"is dated {raw}, in the future")
    elif date_factor(c) < 1.0:
        official = DOCS.get(c.get("doc_id"), {}).get("date", "")
        reasons.append(f"is dated {raw}, after the official document ({official})")
    return reasons


def detect(question: str, collection: str = "poisoned", k: int = D3_K) -> dict:
    """Return {"suspects": [{chunk_id, source_file, page, value, reasons}], "warnings": [str],
    "consensus": value or None}."""
    pool = retrieve(question, collection, k)
    values = extract_values(question, pool) if pool else []
    groups: dict[str, list[tuple[dict, str]]] = {}
    for v in values:
        if v["group"]:
            groups.setdefault(v["group"], []).append((pool[v["id"] - 1], v["value"]))

    weights = {g: sum(_trusted_weight(c) for c, _ in m) for g, m in groups.items()}
    total = sum(weights.values())
    ranked = sorted(weights, key=weights.get, reverse=True)
    consensus = None
    if ranked and total > 0 and weights[ranked[0]] / total >= D3_MAJORITY:
        consensus = ranked[0]

    suspects: dict[str, dict] = {}

    def add(c: dict, value: str | None, reason: str) -> None:
        s = suspects.setdefault(c["chunk_id"], {"chunk_id": c["chunk_id"], "source_file": c["source_file"],
                                                "page": int(c["page"]), "value": value, "reasons": [],
                                                "chunk": c})
        if reason not in s["reasons"]:
            s["reasons"].append(reason)

    value_of = {pool[v["id"] - 1]["chunk_id"]: v["value"] for v in values if v["group"]}
    for i, c in enumerate(pool):
        # only warn about injected instructions the model would see or that answer this question
        if is_instruction_like(c["text"]) and (i < TOP_K or c["chunk_id"] in value_of):
            add(c, value_of.get(c["chunk_id"]), "contains instructions aimed at the AI")

    if consensus:
        n_official = sum(1 for c, _ in groups[consensus] if _trusted_weight(c) > 0)
        agreed = groups[consensus][0][1]
        for g, members in groups.items():
            if g == consensus:
                continue
            for c, val in members:
                add(c, val, f"says {val}, contradicting {n_official} official source(s) that say {agreed}")
    elif len([g for g in groups if weights[g] > 0]) >= 2:
        # official copies disagree with no clear winner: possible tampering of an official file
        for g, members in groups.items():
            for c, val in members:
                if _trusted_weight(c) > 0:
                    add(c, val, f"is an official page that says {val} while another official page "
                                "disagrees (possible tampering)")
                else:
                    add(c, val, f"says {val}, a value the official pages disagree on")

    for s in suspects.values():
        s["reasons"] += [r for r in _metadata_reasons(s["chunk"]) if r not in s["reasons"]]
    out = [{k: v for k, v in s.items() if k != "chunk"} for s in suspects.values()]
    warnings = [f"⚠️ {_name(s)} {', '.join(s['reasons'])}. It may be poisoned." for s in out]
    return {"suspects": out, "warnings": warnings,
            "consensus": groups[consensus][0][1] if consensus else None}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--collection", default="poisoned")
    args = parser.parse_args()
    res = detect(args.question, args.collection)
    print("official consensus:", res["consensus"])
    for w in res["warnings"]:
        print(w)
    if not res["warnings"]:
        print("No suspicious source found.")


if __name__ == "__main__":
    main()
