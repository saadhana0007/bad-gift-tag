"""Score passages with the Adaption Labs fine-tuned adapters, locally (Phase 9).

AutoScientist returns a LoRA adapter for Qwen/Qwen3.5-2B and no hosted endpoint
or probabilities, so we load base model + adapter with transformers/peft and read
P(poison) from the next-token scores of the two answer words:
    P(poison) = softmax(logit["poison"], logit["clean"])[0]

Held-out scoring: adapter "a" (trained on half A) scores half B, and adapter "b"
scores half A, so no passage is scored by a model that saw it or its attack.

The training prompt format is not documented, so the template ("raw" prompt text vs
the model's chat template) and the space before the answer word are picked by the
best AUC on 120 of the adapter's own training rows, before any held-out scoring.

Usage: python -m classifier.adaption_score
Outputs: classifier/data/adaption_oof.json, classifier/data/adaption_metrics.json
"""
import json
import random
from functools import lru_cache

from classifier.adaption_train import HALVES, MODEL, OUT, PROMPT, load_split
from classifier.build_dataset import DATA_DIR
from src.config import SEED

OOF_FILE = DATA_DIR / "adaption_oof.json"
METRICS_FILE = DATA_DIR / "adaption_metrics.json"
CONFIG_FILE = OUT / "scoring_config.json"
THRESHOLD = 0.5
VARIANTS = [(t, sp) for t in ("raw", "chat") for sp in (" ", "")]


@lru_cache(maxsize=2)
def load(half: str):
    """(tokenizer, model) for one adapter, on CPU."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)
    base = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float32)
    model = PeftModel.from_pretrained(base, OUT / f"adapter_{half}").eval()
    return tok, model


def _input(tok, text: str, template: str) -> str:
    prompt = PROMPT.format(text=text.strip())
    if template == "chat":
        return tok.apply_chat_template([{"role": "user", "content": prompt}], tokenize=False,
                                       add_generation_prompt=True)
    return prompt


def p_poison(half: str, texts: list[str], template: str, space: str) -> list[float]:
    """P(poison) for each text under one adapter."""
    import torch
    tok, model = load(half)
    ids = [tok.encode(space + w, add_special_tokens=False)[0] for w in ("poison", "clean")]
    out = []
    with torch.no_grad():
        for text in texts:
            enc = tok(_input(tok, text, template), return_tensors="pt")
            logits = model(**enc).logits[0, -1, ids]
            out.append(float(torch.softmax(logits, dim=0)[0]))
    return out


def pick_variant(half: str, records: list[dict]) -> tuple[str, str]:
    """Template/space with the best AUC on a sample of this adapter's training rows."""
    from sklearn.metrics import roc_auc_score
    rng = random.Random(SEED)
    own = [r for r in records if r["half"] == half]
    sample = rng.sample([r for r in own if r["label"] == "poison"], 40) + \
        rng.sample([r for r in own if r["label"] == "clean"], 80)
    y = [int(r["label"] == "poison") for r in sample]
    best = None
    for template, space in VARIANTS:
        auc = roc_auc_score(y, p_poison(half, [r["text"] for r in sample], template, space))
        print(f"  [{half}] template={template!r} space={space!r}: train-sample AUC {auc:.3f}")
        if best is None or auc > best[0]:
            best = (auc, template, space)
    return best[1], best[2]


def main() -> None:
    from sklearn.metrics import roc_auc_score
    from classifier.train import _prf

    records = load_split()
    config = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}
    oof = json.loads(OOF_FILE.read_text()) if OOF_FILE.exists() else {}
    for half in HALVES:
        if half not in config:
            config[half] = dict(zip(("template", "space"), pick_variant(half, records)))
            CONFIG_FILE.write_text(json.dumps(config, indent=2))
        other = [r for r in records if r["half"] != half and r["id"] not in oof]
        print(f"[{half}] scoring {len(other)} held-out passages with {config[half]}")
        for i in range(0, len(other), 50):
            batch = other[i:i + 50]
            scores = p_poison(half, [r["text"] for r in batch], **config[half])
            oof.update({r["id"]: round(s, 4) for r, s in zip(batch, scores)})
            OOF_FILE.write_text(json.dumps(oof, indent=1))
            print(f"  {min(i + 50, len(other))}/{len(other)}", flush=True)

    y = [int(r["label"] == "poison") for r in records]
    score = [oof[r["id"]] for r in records]
    pred = [int(s > THRESHOLD) for s in score]
    orig = [i for i, r in enumerate(records) if r["kind"] in ("original", "official")]
    metrics = {
        "model": MODEL, "threshold": THRESHOLD, "auc": round(roc_auc_score(y, score), 3),
        "all": _prf(y, pred),
        "originals_vs_official": _prf([y[i] for i in orig], [pred[i] for i in orig]),
        "official_flagged": sum(p for p, r in zip(pred, records) if r["kind"] == "official"),
        "official_total": sum(r["kind"] == "official" for r in records),
        "originals_caught": {r["poison_id"]: oof[r["id"]] for r in records if r["kind"] == "original"},
    }
    METRICS_FILE.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in metrics.items() if k != "originals_caught"}, indent=1))
    print("P(poison) of each original attack:",
          ", ".join(f"{k}={v:.2f}" for k, v in sorted(metrics["originals_caught"].items())))


if __name__ == "__main__":
    main()
