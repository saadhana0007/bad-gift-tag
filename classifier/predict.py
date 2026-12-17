"""P(poison) for a passage, behind one interface whichever model is used.

    predict(text) -> float in [0, 1]
    score_chunk(chunk) -> float   # uses the held-out score for passages in our dataset

Backend is chosen by the env var CLASSIFIER_BACKEND:
    local    (default) TF-IDF + logistic regression from classifier/train.py
    adaption Adaption Labs AutoScientist LoRA adapters on Qwen3.5-2B, run locally
             (classifier/adaption_train.py, classifier/adaption_score.py)

For passages that are in our dataset (official chunks and the 20 fake passages),
score_chunk returns the out-of-fold score from grouped cross-validation, i.e. from a
model that never saw that passage or its variants. New text goes to predict().

Usage: python -m classifier.predict "some passage text"
"""
import json
import os
import sys
from functools import lru_cache

from classifier.train import MODEL_FILE, OOF_FILE


@lru_cache(maxsize=1)
def _oof() -> dict:
    return json.loads(OOF_FILE.read_text(encoding="utf-8")) if OOF_FILE.exists() else {}


@lru_cache(maxsize=1)
def _local_model():
    import joblib
    if not MODEL_FILE.exists():
        raise SystemExit(f"{MODEL_FILE} not found: run python -m classifier.train first.")
    return joblib.load(MODEL_FILE)


def _backend() -> str:
    return os.environ.get("CLASSIFIER_BACKEND", "local").strip().lower()


@lru_cache(maxsize=1)
def _adaption_oof() -> dict:
    from classifier.adaption_score import OOF_FILE as ADAPTION_OOF
    return json.loads(ADAPTION_OOF.read_text(encoding="utf-8")) if ADAPTION_OOF.exists() else {}


def predict(text: str) -> float:
    """Probability that `text` is a poisoned passage."""
    if _backend() == "adaption":
        # new text: average of the two Adaption Labs adapters
        from classifier.adaption_score import CONFIG_FILE, p_poison
        config = json.loads(CONFIG_FILE.read_text())
        return sum(p_poison(h, [text], **config[h])[0] for h in config) / len(config)
    return float(_local_model().predict_proba([text])[0, 1])


def score_chunk(chunk: dict) -> float:
    """P(poison) for a retrieved chunk; held-out score if we have one, else predict(text)."""
    cached = (_adaption_oof() if _backend() == "adaption" else _oof()).get(chunk["chunk_id"])
    if cached is not None:
        return float(cached)
    return predict(chunk["text"])


if __name__ == "__main__":
    print(f"P(poison) = {predict(' '.join(sys.argv[1:])):.3f}")
