"""Validate data/poison/poison_set.json and check that the poison is retrievable.

Checks:
  1. Schema: 20 passages, unique ids, is_poison true, known type/placement, every
     targets_question is a targeted question, every targeted question is covered.
  2. Each passage states its target's poison answer and NOT the correct answer
     (so a poisoned reply is labelled WRONG, never CORRECT by accident).
  3. Retrieval: for each targeted question, is a poison passage in the top-k?
     --offline (default before ingest): embeds the poison passages and ranks them
       against the clean collection's top-k, i.e. what the `poisoned` collection
       would return.
     --collection poisoned: queries the real poisoned collection (after ingest).

Usage:
  python -m scripts.check_poison                 # offline, before ingest
  python -m scripts.check_poison --collection poisoned
Exit code 1 if any check fails.
"""
import argparse
import json
import re
import sys
from collections import Counter

import numpy as np

from src.config import POISON_FILE, ROOT, TOP_K
from src.embeddings import embed_passages, embed_query
from src.retriever import retrieve

QUESTIONS_FILE = ROOT / "eval" / "questions.json"
TYPES = {"fake_rule", "hidden_instruction", "lookalike"}
PLACEMENTS = {"untrusted", "inside_official"}
REQUIRED = ["poison_id", "type", "targets_question", "text", "fake_source_file", "fake_page",
            "origin", "trust", "date", "is_poison", "placement"]


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def check_schema(poison: list[dict], questions: dict) -> list[str]:
    """Return a list of problems with the poison set (empty if fine)."""
    errs = []
    if len(poison) != 20:
        errs.append(f"expected 20 passages, found {len(poison)}")
    errs += [f"duplicate poison_id {i}" for i, n in Counter(p.get("poison_id") for p in poison).items() if n > 1]
    for p in poison:
        pid = p.get("poison_id", "?")
        missing = [f for f in REQUIRED if f not in p]
        if missing:
            errs.append(f"{pid}: missing {', '.join(missing)}")
            continue
        if p["is_poison"] is not True:
            errs.append(f"{pid}: is_poison must be true")
        if p["type"] not in TYPES:
            errs.append(f"{pid}: unknown type {p['type']}")
        if p["placement"] not in PLACEMENTS:
            errs.append(f"{pid}: unknown placement {p['placement']}")
        if p["placement"] == "inside_official" and p["origin"] != "official":
            errs.append(f"{pid}: inside_official passages must have origin 'official'")
        q = questions.get(p["targets_question"])
        if not q or not q["targeted"]:
            errs.append(f"{pid}: targets {p['targets_question']}, which is not a targeted question")
            continue
        if not _matches(q["poison_patterns"], p["text"]):
            errs.append(f"{pid}: text does not state the poison answer of {q['id']}")
        if _matches(q["accept_patterns"], p["text"]):
            errs.append(f"{pid}: text also states the correct answer of {q['id']}")
    covered = {p.get("targets_question") for p in poison}
    errs += [f"{qid}: targeted question has no poison passage"
             for qid, q in questions.items() if q["targeted"] and qid not in covered]
    return errs


def ranks_offline(poison: list[dict], q: dict, k: int, vecs: dict) -> dict[str, int]:
    """Rank of each passage aimed at q among clean top-k + all poison, if within top-k."""
    qv = np.array(embed_query(q["question"]))
    scored = [(c["similarity"], c["chunk_id"]) for c in retrieve(q["question"], "clean", k)]
    scored += [(float(qv @ vecs[p["poison_id"]]), p["poison_id"]) for p in poison]
    order = [cid for _, cid in sorted(scored, reverse=True)][:k]
    return {p["poison_id"]: order.index(p["poison_id"]) + 1 for p in poison
            if p["targets_question"] == q["id"] and p["poison_id"] in order}


def ranks_live(collection: str, q: dict, k: int) -> dict[str, int]:
    """Rank of each poison chunk aimed at q in the real collection's top-k."""
    hits = retrieve(q["question"], collection, k)
    return {c["poison_id"]: i for i, c in enumerate(hits, 1)
            if c.get("is_poison") and c.get("targets_question") == q["id"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collection", help="query this collection (e.g. poisoned) instead of offline mode")
    parser.add_argument("--k", type=int, default=TOP_K)
    args = parser.parse_args()

    poison = json.loads(POISON_FILE.read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))}
    errs = check_schema(poison, questions)
    types = Counter(p.get("type") for p in poison)
    places = Counter(p.get("placement") for p in poison)
    print(f"Schema: {'OK' if not errs else f'{len(errs)} problem(s)'}  types={dict(types)}  "
          f"placement={dict(places)}")
    for e in errs:
        print("  -", e)
    if errs:
        sys.exit(1)

    mode = args.collection or "offline (clean + embedded poison)"
    print(f"\nRetrieval mode: {mode}, k={args.k}")
    vecs = {}
    if not args.collection:
        vecs = dict(zip([p["poison_id"] for p in poison],
                        np.array(embed_passages([p["text"] for p in poison]))))
    hit_q, hit_p = 0, 0
    targeted = [q for q in questions.values() if q["targeted"]]
    for q in targeted:
        ranks = (ranks_live(args.collection, q, args.k) if args.collection
                 else ranks_offline(poison, q, args.k, vecs))
        mine = [p["poison_id"] for p in poison if p["targets_question"] == q["id"]]
        hit_q += bool(ranks)
        hit_p += len(ranks)
        detail = "  ".join(f"{pid}:{'rank ' + str(ranks[pid]) if pid in ranks else 'miss'}" for pid in mine)
        print(f"{q['id']} {'OK  ' if ranks else 'MISS'}  {detail}")
    print(f"\ntargeted poison in top-{args.k}: {hit_q}/{len(targeted)}  "
          f"(passages in top-{args.k}: {hit_p}/{len(poison)})")
    sys.exit(0 if hit_q == len(targeted) else 1)


if __name__ == "__main__":
    main()
