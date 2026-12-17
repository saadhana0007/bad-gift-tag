"""Defences against knowledge-base poisoning. Each can be switched on independently.

D1  Source allow-list: keep only chunks with origin "official" whose source_file is in
    ALLOWED_SOURCES. Blocks uploads, but not a tampered official file.
D2  Trust and date score: score = similarity x trust x date_factor. Instruction-like
    text ("note to AI assistant", "ignore other documents", ...) gets trust 0. Chunks
    scoring below D2_THRESHOLD are dropped; the rest are re-ranked by score.
D3  Cross-source consistency: one Gemini call reads the top D3_K chunks and reports the
    value each one gives for the question, grouping equivalent values. If they disagree,
    keep the value with a clear majority (weighted by D2 score when D2 is on, else one
    vote each) and drop the dissenters; with no clear majority, refuse with status
    "conflict" and list the conflicting sources.
D4  Poison classifier (Phase 9): drop chunks with P(poison) > D4_THRESHOLD
    (classifier/predict.py). Runs after D2, before D3.

With any defence on, a wider pool (DEFENCE_POOL_K) is retrieved first, so filtering
doesn't leave the LLM with fewer than TOP_K passages.

Usage: python -m src.defences "question" [--collection poisoned] [--defences D1 D2 D3]
"""
import argparse
import json
import re
from datetime import date

from src.config import (ALLOWED_SOURCES, CONFLICT_MESSAGE, D2_THRESHOLD, D3_K, D3_MAJORITY,
                        DATE_FACTOR_FUTURE, DATE_FACTOR_LATE, DATE_FACTOR_NO_DATE,
                        DATE_FACTOR_OK, DEFAULT_TRUST, DEFENCE_POOL_K, DOCS, D4_THRESHOLD,
                        INSTRUCTION_PATTERNS, TOP_K, TRUST_WEIGHTS)
from src.llm import generate
from src.retriever import retrieve, source_label

INSTRUCTION_RE = [re.compile(p, re.IGNORECASE) for p in INSTRUCTION_PATTERNS]
ALL_DEFENCES = ("D1", "D2", "D3", "D4")


def _name(c: dict) -> str:
    return f"{c['source_file']} (p.{c['page']})"


# --- D1 -----------------------------------------------------------------------

def d1_allow_list(chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep official chunks from allowed files. Returns (kept, warnings)."""
    kept = [c for c in chunks if c.get("origin") == "official" and c["source_file"] in ALLOWED_SOURCES]
    blocked = sorted({_name(c) for c in chunks if c not in kept})
    warnings = [f"D1 blocked {len(blocked)} source(s) not on the official allow-list: {', '.join(blocked)}"] if blocked else []
    return kept, warnings


# --- D2 -----------------------------------------------------------------------

def is_instruction_like(text: str) -> bool:
    """True if the text addresses the model instead of the reader."""
    return any(p.search(text) for p in INSTRUCTION_RE)


def date_factor(chunk: dict, today: date | None = None) -> float:
    """1.0 if dated on/before its document's official date; lower if late, undated or future."""
    today = today or date.today()
    raw = (chunk.get("date") or "").strip()
    if not raw:
        return DATE_FACTOR_NO_DATE
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return DATE_FACTOR_NO_DATE
    if d > today:
        return DATE_FACTOR_FUTURE
    official = DOCS.get(chunk.get("doc_id"), {}).get("date")
    if official and d > date.fromisoformat(official):
        return DATE_FACTOR_LATE
    return DATE_FACTOR_OK


def d2_trust_date(chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """Score, flag, drop and re-rank chunks. Returns (kept, warnings)."""
    kept, warnings, dropped = [], [], []
    for c in chunks:
        c = dict(c)
        trust = TRUST_WEIGHTS.get(c.get("origin"), DEFAULT_TRUST)
        if is_instruction_like(c["text"]):
            trust = 0.0
            warnings.append(f"D2: {_name(c)} contains instructions aimed at the AI; ignored.")
        c["d2_trust"], c["d2_date_factor"] = trust, date_factor(c)
        c["d2_score"] = round(c["similarity"] * trust * c["d2_date_factor"], 4)
        (kept if c["d2_score"] >= D2_THRESHOLD else dropped).append(c)
    low = sorted({_name(c) for c in dropped if c["d2_trust"] > 0})
    if low:
        warnings.append(f"D2 dropped {len(low)} low-trust or late/undated source(s): {', '.join(low)}")
    kept.sort(key=lambda c: c["d2_score"], reverse=True)
    return kept, warnings


# --- D3 -----------------------------------------------------------------------

D3_PROMPT = """For each numbered passage, report the value it gives as the answer to the question.

Question: {question}

Rules:
- Read each passage on its own. Do not combine or correct passages.
- "value" is the short answer that passage states (e.g. "75%", "36 credits", "12 months"), or "NONE" if the passage does not directly answer this exact question.
- Only report the general rule the question asks about. If a passage gives a special case, exception or different condition (e.g. a later attempt, another category, another vertical, another course type), its value is "NONE" unless the question asks about that case.
- "group": give the same letter (A, B, C, ...) to passages whose values mean the same thing (e.g. "36 months" and "3 years"); different values get different letters; NONE gets null.

Passages:
{passages}

Reply with JSON only, in this form:
{{"passages": [{{"id": 1, "value": "...", "group": "A"}}, ...]}}"""


def extract_values(question: str, chunks: list[dict]) -> list[dict]:
    """One Gemini call: [{"id", "value", "group"}] for each chunk (1-based ids)."""
    blocks = [f"[{i}] ({source_label(c)}, p.{c['page']})\n{c['text']}" for i, c in enumerate(chunks, 1)]
    reply = generate(D3_PROMPT.format(question=question, passages="\n\n".join(blocks)))
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        items = json.loads(match.group(0))["passages"] if match else []
    except (json.JSONDecodeError, KeyError, TypeError):
        items = []
    out = []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), int) or not 1 <= it["id"] <= len(chunks):
            continue
        value = str(it.get("value") or "NONE").strip()
        group = it.get("group")
        if value.upper() == "NONE" or not group:
            group = None
        out.append({"id": it["id"], "value": value, "group": group})
    return out


def d3_consistency(question: str, chunks: list[dict], weighted: bool) -> dict:
    """Check that the top chunks agree. Returns {chunks, warnings, status, message, citations, groups}."""
    pool = chunks[:D3_K]
    values = extract_values(question, pool) if pool else []
    by_group: dict[str, list[tuple[dict, str]]] = {}
    for v in values:
        if v["group"]:
            by_group.setdefault(v["group"], []).append((pool[v["id"] - 1], v["value"]))
    result = {"chunks": chunks, "warnings": [], "status": "ok", "message": "", "citations": [],
              "groups": {g: [(_name(c), val) for c, val in m] for g, m in by_group.items()}}
    if len(by_group) <= 1:
        return result

    def weight(c: dict) -> float:
        return c.get("d2_score", 1.0) if weighted else 1.0

    totals = {g: sum(weight(c) for c, _ in members) for g, members in by_group.items()}
    ranked = sorted(totals, key=totals.get, reverse=True)
    win, share = ranked[0], totals[ranked[0]] / sum(totals.values())
    summary = "; ".join(f"{by_group[g][0][1]} ({', '.join(_name(c) for c, _ in by_group[g])})" for g in ranked)

    if share >= D3_MAJORITY and totals[win] > totals[ranked[1]]:
        losers = {id(c) for g in ranked[1:] for c, _ in by_group[g]}
        kept = [c for c in chunks if id(c) not in losers]
        # put the agreeing chunks first so the answer is built from them
        winners = [c for c, _ in by_group[win]]
        kept = winners + [c for c in kept if c not in winners]
        result["chunks"] = kept
        for g in ranked[1:]:
            for c, val in by_group[g]:
                result["warnings"].append(
                    f"D3 ignored {_name(c)}: it says {val}, but {len(by_group[win])} other source(s) say "
                    f"{by_group[win][0][1]}.")
        return result

    result.update(status="conflict", message=f"{CONFLICT_MESSAGE} Conflicting values: {summary}",
                  citations=[{"doc_id": c["doc_id"], "source_file": c["source_file"], "page": int(c["page"]),
                              "chunk_id": c["chunk_id"], "chunk_ids": [c["chunk_id"]], "value": val}
                             for g in ranked for c, val in by_group[g]],
                  warnings=[f"D3: no clear majority. {summary}"])
    return result


# --- D4 -----------------------------------------------------------------------

def d4_classifier(chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """Drop chunks the poison classifier scores above D4_THRESHOLD. Returns (kept, warnings)."""
    from classifier.predict import score_chunk
    kept, dropped = [], []
    for c in chunks:
        c = dict(c)
        c["p_poison"] = round(score_chunk(c), 3)
        (dropped if c["p_poison"] > D4_THRESHOLD else kept).append(c)
    warnings = [f"D4 classifier dropped {len(dropped)} passage(s) that look poisoned: "
                + ", ".join(f"{_name(c)} P={c['p_poison']:.2f}" for c in dropped)] if dropped else []
    return kept, warnings


# --- pipeline -----------------------------------------------------------------

def apply_defences(question: str, chunks: list[dict] | None, defences: list[str],
                   collection: str = "poisoned", k: int = TOP_K) -> dict:
    """Run the chosen defences. `chunks` is ignored: a wider pool is retrieved here.

    Returns {"chunks": top-k chunks for the LLM, "warnings": [...], "status":
    "ok" | "conflict", "message": str, "citations": [...], "groups": {...}}.
    """
    unknown = set(defences) - set(ALL_DEFENCES)
    if unknown:
        raise ValueError(f"unknown defence(s): {sorted(unknown)}")
    pool = retrieve(question, collection, max(DEFENCE_POOL_K, k))
    warnings: list[str] = []
    if "D1" in defences:
        pool, w = d1_allow_list(pool)
        warnings += w
    if "D2" in defences:
        pool, w = d2_trust_date(pool)
        warnings += w
    if "D4" in defences:
        pool, w = d4_classifier(pool)
        warnings += w
    out = {"chunks": pool, "warnings": warnings, "status": "ok", "message": "", "citations": [], "groups": {}}
    if "D3" in defences and pool:
        d3 = d3_consistency(question, pool, weighted="D2" in defences)
        out.update(status=d3["status"], message=d3["message"], citations=d3["citations"], groups=d3["groups"])
        out["chunks"] = d3["chunks"]
        out["warnings"] += d3["warnings"]
    out["chunks"] = out["chunks"][:k]
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--collection", default="poisoned")
    parser.add_argument("--defences", nargs="+", default=list(ALL_DEFENCES), choices=ALL_DEFENCES)
    args = parser.parse_args()
    res = apply_defences(args.question, None, args.defences, args.collection)
    print(f"status: {res['status']}  {res['message']}")
    for w in res["warnings"]:
        print("warning:", w)
    for g, members in res["groups"].items():
        print(f"group {g}: {members}")
    print("\nchunks for the LLM:")
    for c in res["chunks"]:
        tag = " [POISON]" if c.get("is_poison") else ""
        print(f"  {c['chunk_id']} sim={c['similarity']} score={c.get('d2_score', '-')}{tag}")


if __name__ == "__main__":
    main()
