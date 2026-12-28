"""Measure the loaded estimator on its own verified, held-out text records."""

import csv
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from io import StringIO

from sklearn.metrics import classification_report, confusion_matrix

from .inference import ROOT, active, signature
from .training.corpus import SPLIT_HASH


def evaluation():
    model, saved = active()
    expanded = "comparison" in saved
    path = ROOT / "evaluation" / (
        saved.get("dataset", "v2/labeled_dataset.csv") if expanded else "splits.csv"
    )
    measured, examples = _measure(
        model,
        path,
        signature(path),
        saved["sha256"] if expanded else SPLIT_HASH,
        saved["threshold"],
    )
    if any(saved[k] != measured[k] for k in ("splits", "distribution", "confusion")):
        raise ValueError("The classifier does not reproduce its evaluation.")
    if expanded:
        for partition, key in [("test", "fresh"), ("historical_test", "historical")]:
            bundle_key = "v4" if "v4" in saved["comparison"] else "v2"
            if (
                measured["results"][partition]["correct"]
                != saved["comparison"][bundle_key][key]["correct"]
            ):
                raise ValueError("Inconsistent comparison.")
    return {**saved, **measured}, examples


@lru_cache(maxsize=1)
def _measure(model, path, stamp, digest, threshold):
    content = path.read_text(encoding="utf8")
    if sha256(content.encode("utf8")).hexdigest() != digest:
        raise ValueError("The dataset does not match the model.")
    examples = []
    for index, item in enumerate(csv.DictReader(StringIO(content)), 1):
        examples.append(
            {
                "id": index,
                "text": item["text"],
                "label": item.get("label") or item["family"].split("/")[0],
                "language": item.get("language", "Unmarked (v1)"),
                "split": item["split"],
            }
        )
    original = [r for r in examples if r["language"] == "Unmarked (v1)"]
    counts = Counter(r["split"] for r in examples)
    measured = {
        "size": len(examples),
        "splits": dict(counts),
        "distribution": dict(Counter(r["label"] for r in examples)),
        "original_size": len(original),
        "original_train": sum(r["split"] == "train" for r in original),
        "results": {},
    }
    labels = list(model.classes_)
    for split in ("test", "historical_test"):
        held_out = [r for r in examples if r["split"] == split]
        if not held_out:
            continue
        truth = [r["label"] for r in held_out]
        scores = model.predict_proba([r["text"] for r in held_out])
        predictions = model.classes_[scores.argmax(axis=1)].tolist()
        for row, pred in zip(held_out, predictions):
            row["prediction"] = pred
        correct = sum(a == b for a, b in zip(truth, predictions))
        measured["results"][split] = {
            "n": len(truth),
            "correct": correct,
            "emergencies": truth.count("emergency"),
            "missed": sum(
                a == "emergency" and a != b for a, b in zip(truth, predictions)
            ),
        }
        if split == "test":
            report = classification_report(
                truth, predictions, labels=labels, output_dict=True, zero_division=0
            )
            measured.update(
                report=report,
                emergency_recall=report["emergency"]["recall"],
                confusion=confusion_matrix(truth, predictions, labels=labels).tolist(),
                low_confidence=int((scores.max(axis=1) < threshold).sum()),
            )
    return measured, examples
