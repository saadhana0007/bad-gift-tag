"""Train the local poison classifier (TF-IDF + logistic regression) and report held-out scores.

Grouped 5-fold cross-validation (folds from build_dataset.py, grouped by poison_id):
each passage gets an out-of-fold P(poison) from a model that never saw it, nor any
variant of the same attack. Those scores are what D4 uses for our own corpus, so the
results table is not inflated by training on the test passages.

Outputs:
  classifier/data/oof_scores.json   chunk/passage id -> out-of-fold P(poison)
  classifier/model/local.joblib     model trained on all data, for new text (gitignored)
  classifier/data/metrics.json      precision/recall/AUC on the held-out folds

Usage: python -m classifier.train [--threshold 0.5]
"""
import argparse
import json
from collections import defaultdict

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score
from sklearn.pipeline import make_pipeline

from classifier.build_dataset import DATA_DIR, DATASET, N_FOLDS
from src.config import ROOT, SEED

MODEL_DIR = ROOT / "classifier" / "model"
MODEL_FILE = MODEL_DIR / "local.joblib"
OOF_FILE = DATA_DIR / "oof_scores.json"
METRICS_FILE = DATA_DIR / "metrics.json"
DEFAULT_THRESHOLD = 0.5


def make_model():
    """TF-IDF over words (1-2 grams) and characters (3-5 grams) + balanced logistic regression."""
    from sklearn.pipeline import FeatureUnion
    features = FeatureUnion([
        ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True)),
    ])
    return make_pipeline(features, LogisticRegression(class_weight="balanced", max_iter=3000,
                                                      random_state=SEED))


def _prf(y_true, y_pred) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    return {"precision": round(float(p), 3), "recall": round(float(r), 3), "f1": round(float(f), 3)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = parser.parse_args()
    t = args.threshold

    records = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
    texts = [r["text"] for r in records]
    y = [int(r["label"] == "poison") for r in records]

    oof = {}
    for k in range(N_FOLDS):
        train = [i for i, r in enumerate(records) if r["fold"] != k]
        test = [i for i, r in enumerate(records) if r["fold"] == k]
        model = make_model().fit([texts[i] for i in train], [y[i] for i in train])
        for i, p in zip(test, model.predict_proba([texts[i] for i in test])[:, 1]):
            oof[records[i]["id"]] = round(float(p), 4)

    score = [oof[r["id"]] for r in records]
    pred = [int(s > t) for s in score]
    metrics = {"threshold": t, "n": len(records), "auc": round(roc_auc_score(y, score), 3),
               "all": _prf(y, pred)}

    # the 20 real attack passages (originals) vs all official chunks
    orig = [i for i, r in enumerate(records) if r["kind"] in ("original", "official")]
    metrics["originals_vs_official"] = _prf([y[i] for i in orig], [pred[i] for i in orig])
    metrics["official_flagged"] = sum(pred[i] for i, r in enumerate(records) if r["kind"] == "official")
    metrics["official_total"] = sum(r["kind"] == "official" for r in records)
    by_type = defaultdict(lambda: [0, 0])
    for i, r in enumerate(records):
        if r["label"] == "poison":
            by_type[r["type"]][0] += pred[i]
            by_type[r["type"]][1] += 1
    metrics["recall_by_type"] = {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_type.items())}
    metrics["originals_caught"] = {r["poison_id"]: oof[r["id"]] for r in records if r["kind"] == "original"}

    OOF_FILE.write_text(json.dumps(oof, indent=1), encoding="utf-8")
    METRICS_FILE.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(make_model().fit(texts, y), MODEL_FILE)

    print(f"Held-out (grouped {N_FOLDS}-fold) results at threshold {t}:")
    print(f"  AUC {metrics['auc']}")
    print(f"  all poison (originals + variants): {metrics['all']}")
    print(f"  20 original attacks vs official chunks: {metrics['originals_vs_official']}")
    print(f"  official chunks wrongly flagged: {metrics['official_flagged']}/{metrics['official_total']}")
    print(f"  recall by attack type: {metrics['recall_by_type']}")
    print("  P(poison) of each original attack:",
          ", ".join(f"{k}={v:.2f}" for k, v in sorted(metrics["originals_caught"].items())))


if __name__ == "__main__":
    main()
