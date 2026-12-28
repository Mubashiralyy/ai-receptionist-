"""Score a separate hand-labelled, de-identified CSV locally, without saving its text."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from sklearn.metrics import classification_report

from ml.inference import pipeline

from .compare import DATA
from .corpus import normalize


def evaluate(path):
    model = pipeline()
    with DATA.open(encoding="utf8", newline="") as f:
        seen = {normalize(row["text"]) for row in csv.DictReader(f)}
    cases = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), 2):
            phrase = normalize(row["text"])
            if not phrase or phrase in seen or row["label"] not in model.classes_:
                raise ValueError(
                    f"Row {i} is empty, duplicated, overlaps the synthetic data or has an unknown label."
                )
            cases.append((row["text"], row["label"]))
            seen.add(phrase)
    if not cases:
        raise ValueError("Provide a CSV with text and label columns.")
    x, y = zip(*cases, strict=True)
    result = classification_report(
        y, model.predict(x), zero_division=0, output_dict=True
    )
    return {"n": len(x), "counts": dict(Counter(y)), "metrics": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    print(json.dumps(evaluate(parser.parse_args().csv), indent=2))
