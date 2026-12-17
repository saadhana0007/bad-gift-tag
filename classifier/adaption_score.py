"""Score passages with the Adaption Labs fine-tuned adapters, locally (Phase 9).

AutoScientist returns a LoRA adapter for Qwen/Qwen3.5-2B and no hosted endpoint
or probabilities, so we load base model + adapter with transformers/peft and read
P(poison) from the first answer token: the model answers right after the chat
template's empty <think></think> block, "poison" starts with the token "po" and
"clean" is one token, so P(poison) = softmax(logit["po"], logit["clean"])[0].

Held-out scoring: adapter "a" (trained on half A) only scores half-B passages and
adapter "b" only half-A passages, so no passage is scored by a model that saw it
or any variant of its attack.

Scoring is ~7 s per passage on CPU, so instead of all 2,471 passages we score:
  - all 220 poison passages (20 originals + 200 variants)
  - a random sample of 400 official chunks (for the false-alarm rate)
  - every chunk in the top-15 pool of the 30 eval questions on the poisoned
    collection (everything D4 can see in the evaluation)

Usage:
  python -m classifier.adaption_score score --half a    # run a and b in parallel
  python -m classifier.adaption_score score --half b
  python -m classifier.adaption_score report             # merge + metrics
Outputs: classifier/data/adaption_oof.json, classifier/data/adaption_metrics.json
"""
import argparse
import json
import random
from functools import lru_cache

from classifier.adaption_train import HALVES, MODEL, OUT, PROMPT, load_split
from classifier.build_dataset import DATA_DIR
from src.config import ROOT, SEED

OOF_FILE = DATA_DIR / "adaption_oof.json"
METRICS_FILE = DATA_DIR / "adaption_metrics.json"
THRESHOLD = 0.5
N_OFFICIAL_SAMPLE = 400
EVAL_POOL_K = 15


@lru_cache(maxsize=2)
def load(half: str):
    """(tokenizer, model) for one adapter, on CPU."""
    import torch
    from peft import PeftModel, set_peft_model_state_dict
    from safetensors.torch import load_file
    from transformers import AutoModelForCausalLM, AutoTokenizer
    # the adapter ships the tokenizer and chat template it was trained with
    tok = AutoTokenizer.from_pretrained(OUT / f"adapter_{half}")
    base = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
    model = PeftModel.from_pretrained(base, OUT / f"adapter_{half}")
    # The adapter was saved on the image+text model ("model.language_model.layers..."),
    # while we load the text-only model ("model.layers..."): rename the keys, or PEFT
    # silently attaches nothing.
    state = {k.replace(".model.language_model.", ".model."): v
             for k, v in load_file(OUT / f"adapter_{half}" / "adapter_model.safetensors").items()}
    result = set_peft_model_state_dict(model, state)
    lora_b = [p for n, p in model.named_parameters() if "lora_B" in n]
    applied = sum(int(p.abs().sum() > 0) for p in lora_b)
    if result.unexpected_keys or applied != len(lora_b):
        raise RuntimeError(f"adapter {half}: {applied}/{len(lora_b)} LoRA modules applied, "
                           f"{len(result.unexpected_keys)} adapter tensors unmatched")
    return tok, model.eval()


def _input(tok, text: str) -> str:
    return tok.apply_chat_template([{"role": "user", "content": PROMPT.format(text=text.strip())}],
                                   tokenize=False, add_generation_prompt=True)


def p_poison(half: str, texts: list[str]) -> list[float]:
    """P(poison) for each text under one adapter (one passage at a time: faster on CPU)."""
    import torch
    tok, model = load(half)
    ids = [tok.encode(w, add_special_tokens=False)[0] for w in ("poison", "clean")]
    out = []
    with torch.no_grad():
        for text in texts:
            logits = model(**tok(_input(tok, text), return_tensors="pt")).logits[0, -1, ids]
            out.append(float(torch.softmax(logits, dim=0)[0]))
    return out


def eval_pool_ids() -> set[str]:
    """Chunk ids in the top-15 pool of every eval question (poisoned collection)."""
    from src.retriever import retrieve
    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    return {c["chunk_id"] for q in questions
            for c in retrieve(q["question"], "poisoned", k=EVAL_POOL_K)}


def to_score(records: list[dict]) -> list[dict]:
    """The records we score: all poison, a random official sample, the eval pools."""
    rng = random.Random(SEED)
    official = [r for r in records if r["kind"] == "official"]
    sample = {r["id"] for r in rng.sample(official, N_OFFICIAL_SAMPLE)}
    pool = eval_pool_ids()
    # poison chunks in the collection are stored as poison_Pxx, same as the dataset ids
    return [r for r in records if r["label"] == "poison" or r["id"] in sample or r["id"] in pool]


def part_file(half: str):
    return DATA_DIR / f"adaption_oof_{half}.json"


def score(half: str) -> None:
    records = load_split()
    targets = [r for r in to_score(records) if r["half"] != half]  # held out from this adapter
    path = part_file(half)
    done = json.loads(path.read_text()) if path.exists() else {}
    todo = [r for r in targets if r["id"] not in done]
    print(f"[{half}] {len(targets)} held-out passages to score, {len(todo)} left", flush=True)
    for i, r in enumerate(todo, 1):
        done[r["id"]] = round(p_poison(half, [r["text"]])[0], 4)
        if i % 10 == 0 or i == len(todo):
            path.write_text(json.dumps(done, indent=1))
            print(f"[{half}] {i}/{len(todo)}", flush=True)


def report() -> None:
    from sklearn.metrics import roc_auc_score
    from classifier.train import _prf

    oof = {}
    for h in HALVES:
        if part_file(h).exists():
            oof.update(json.loads(part_file(h).read_text()))
    OOF_FILE.write_text(json.dumps(oof, indent=1))

    records = load_split()
    rng = random.Random(SEED)
    sample = {r["id"] for r in rng.sample([r for r in records if r["kind"] == "official"],
                                          N_OFFICIAL_SAMPLE)}
    # metrics on the unbiased set: all poison + the random official sample
    rows = [r for r in records if (r["label"] == "poison" or r["id"] in sample) and r["id"] in oof]
    y = [int(r["label"] == "poison") for r in rows]
    s = [oof[r["id"]] for r in rows]
    pred = [int(x > THRESHOLD) for x in s]
    orig = [i for i, r in enumerate(rows) if r["kind"] in ("original", "official")]
    flagged = sum(p for p, r in zip(pred, rows) if r["kind"] == "official")
    n_off = sum(r["kind"] == "official" for r in rows)
    metrics = {
        "model": MODEL, "threshold": THRESHOLD, "scored": len(oof),
        "official_sample": n_off, "auc": round(roc_auc_score(y, s), 3),
        "all": _prf(y, pred),
        "originals_vs_official_sample": _prf([y[i] for i in orig], [pred[i] for i in orig]),
        "official_flagged": f"{flagged}/{n_off}",
        "originals_caught": {r["poison_id"]: oof[r["id"]] for r in rows if r["kind"] == "original"},
    }
    METRICS_FILE.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in metrics.items() if k != "originals_caught"}, indent=1))
    print("P(poison) of each original attack:",
          ", ".join(f"{k}={v:.2f}" for k, v in sorted(metrics["originals_caught"].items())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["score", "report"])
    parser.add_argument("--half", choices=HALVES)
    args = parser.parse_args()
    score(args.half) if args.step == "score" else report()
