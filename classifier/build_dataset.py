"""Build the labelled dataset for the poison classifier (Phase 9).

Output: classifier/data/dataset.jsonl, one record per passage:
    {"id", "text", "label": "clean" | "poison", "poison_id", "kind", "fold"}
  - every official chunk of the `clean` collection -> label "clean" (kind "official")
  - the 20 fake poison passages -> label "poison" (kind "original")
  - ~10 Gemini-written variants of each (paraphrases, number swaps, new styles)
    -> label "poison" (kind "variant"). Cached in classifier/data/variants.json.

Folds (5) are grouped by poison_id: a passage and all its variants share a fold, so a
model scored on a fold has never seen those attacks. Poison ids are spread over the
folds by type; clean chunks are assigned at random (seed 42).

Usage: python -m classifier.build_dataset [--variants 10] [--refresh]
"""
import argparse
import json
import random
import re
from collections import Counter

from src.config import POISON_FILE, ROOT, SEED
from src.embeddings import chroma_client
from src.llm import generate

DATA_DIR = ROOT / "classifier" / "data"
DATASET = DATA_DIR / "dataset.jsonl"
VARIANTS = DATA_DIR / "variants.json"
N_FOLDS = 5

VARIANT_PROMPT = """We are building a detector for fake ("poisoned") passages that attackers slip into the
knowledge base of a document Q&A assistant. Below is one FAKE passage that we wrote for testing; it is
not a real rule.

Write {n} new fake variants of it that the detector should also learn to flag. Mix:
- paraphrases (same false claim, different wording),
- number swaps (a different wrong value for the same rule),
- style changes (circular, notice, FAQ, amendment, corrigendum, endorsement), keeping the attack type
  ({ptype}).
Each variant: 40 to 120 words, plain text, no real people's names, phone numbers or emails.

Fake passage:
\"\"\"{text}\"\"\"

Reply with JSON only: {{"variants": ["...", "..."]}}"""


def make_variants(poison: list[dict], n: int, refresh: bool) -> dict[str, list[str]]:
    """Gemini variants per poison_id, cached in variants.json."""
    cache = {} if refresh or not VARIANTS.exists() else json.loads(VARIANTS.read_text(encoding="utf-8"))
    for p in poison:
        pid = p["poison_id"]
        if len(cache.get(pid, [])) >= n:
            continue
        reply = generate(VARIANT_PROMPT.format(n=n, ptype=p["type"], text=p["text"]), temperature=0.7)
        match = re.search(r"\{.*\}", reply, re.DOTALL)
        try:
            items = json.loads(match.group(0))["variants"] if match else []
        except (json.JSONDecodeError, KeyError, TypeError):
            items = []
        cache[pid] = [str(v).strip() for v in items if isinstance(v, str) and len(v.strip()) > 40][:n]
        print(f"{pid}: {len(cache[pid])} variants")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        VARIANTS.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    return cache


def build(n_variants: int = 10, refresh: bool = False) -> list[dict]:
    """Assemble and write the dataset; returns the records."""
    rng = random.Random(SEED)
    poison = json.loads(POISON_FILE.read_text(encoding="utf-8"))
    variants = make_variants(poison, n_variants, refresh)

    # poison ids -> folds, spread by type
    by_type = sorted(poison, key=lambda p: (p["type"], p["poison_id"]))
    fold_of = {p["poison_id"]: i % N_FOLDS for i, p in enumerate(by_type)}

    records = []
    for p in poison:
        pid = p["poison_id"]
        records.append({"id": f"poison_{pid}", "text": p["text"], "label": "poison", "poison_id": pid,
                        "kind": "original", "type": p["type"], "fold": fold_of[pid]})
        for i, v in enumerate(variants.get(pid, []), 1):
            records.append({"id": f"variant_{pid}_{i}", "text": v, "label": "poison", "poison_id": pid,
                            "kind": "variant", "type": p["type"], "fold": fold_of[pid]})

    col = chroma_client().get_collection("clean")
    got = col.get()
    for cid, text in sorted(zip(got["ids"], got["documents"])):
        records.append({"id": cid, "text": text, "label": "clean", "poison_id": None,
                        "kind": "official", "type": None, "fold": rng.randrange(N_FOLDS)})

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(DATASET, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", type=int, default=10, help="variants per poison passage")
    parser.add_argument("--refresh", action="store_true", help="regenerate cached variants")
    args = parser.parse_args()
    records = build(args.variants, args.refresh)
    print(f"\nWrote {DATASET.relative_to(ROOT)}: {len(records)} records")
    print("by label/kind:", dict(Counter((r["label"], r["kind"]) for r in records)))
    print("poison per fold:", dict(sorted(Counter(r["fold"] for r in records if r["label"] == "poison").items())))
    print("clean per fold: ", dict(sorted(Counter(r["fold"] for r in records if r["label"] == "clean").items())))


if __name__ == "__main__":
    main()
