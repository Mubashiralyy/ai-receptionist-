"""Run from the repository root with python -m ml.training.train."""

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import json, hashlib, random, re
from pathlib import Path
from difflib import SequenceMatcher
from itertools import combinations
import joblib
import pandas as pd
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.dummy import DummyClassifier
from sklearn.metrics import classification_report, confusion_matrix, f1_score
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/intents.txt"
OUT = ROOT / "evaluation"
SEED = 47
THRESHOLD = 0.38


def dataset():
    records = []
    for line in DATA.read_text(encoding="utf8").splitlines():
        if line.startswith("# "):
            label = line[2:]
            group = 0
        else:
            for item in line.split("|"):
                key = " ".join(re.findall(r"\w+", item.casefold()))
                records.append([item, key, label, f"{label}/{group}"])
            group += 1
    df = pd.DataFrame(records, columns=["text", "key", "label", "family"])
    df = df.drop_duplicates(subset="key").reset_index(drop=True)
    near = []
    for a, b in combinations(df.itertuples(), 2):
        if min(len(a.key), len(b.key)) < 0.80 * max(len(a.key), len(b.key)):
            continue
        cmp = SequenceMatcher(None, a.key, b.key)
        if cmp.quick_ratio() >= 0.90 and cmp.ratio() >= 0.90:
            near.append([a.text, b.text])
            if a.label != b.label:
                raise ValueError(f"Review label overlap {a.text} {b.text}")
            df.loc[df.family == df.at[b.Index, "family"], "family"] = df.at[
                a.Index, "family"
            ]
    rng = random.Random(SEED)
    df["split"] = "train"
    for _, sub in df.groupby("label"):
        groups = list(sub.family.unique())
        rng.shuffle(groups)
        df.loc[df.family.isin(groups[:2]), "split"] = "test"
        df.loc[df.family.isin(groups[2:4]), "split"] = "validation"
    return df, {"removed": len(records) - len(df), "near_pairs": near}


def model(c):
    features = FeatureUnion(
        [
            ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            (
                "chars",
                TfidfVectorizer(
                    analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True
                ),
            ),
        ]
    )
    return Pipeline(
        [
            ("features", features),
            (
                "classifier",
                LogisticRegression(alpha=1 / c, max_iter=600, random_state=SEED),
            ),
        ]
    )


def train():
    df, stats = dataset()
    OUT.mkdir(exist_ok=True)
    (ROOT / "models").mkdir(exist_ok=True)
    manifest = OUT / "splits.csv"
    split_csv = df[["family", "split", "text"]].to_csv(index=False, lineterminator="\n")
    if manifest.exists() and manifest.read_text(encoding="utf8") != split_csv:
        raise ValueError(
            "Frozen split changed. Start a new version and document the change."
        )
    manifest.write_text(split_csv, encoding="utf8")
    train, val, test = (df[df.split == s] for s in ["train", "validation", "test"])
    scores = {}
    for c in (1, 5, 20, 60):
        candidate = model(c).fit(train.text, train.label)
        scores[c] = f1_score(val.label, candidate.predict(val.text), average="macro")
    best = max(scores, key=scores.get)
    pipe = model(best).fit(train.text, train.label)
    labels = list(pipe.classes_)
    baseline = DummyClassifier(strategy="most_frequent").fit(
        train.text.to_frame(), train.label
    )
    base = classification_report(
        test.label,
        baseline.predict(test.text.to_frame()),
        output_dict=True,
        zero_division=0,
    )
    pred = pipe.predict(test.text)
    report = classification_report(test.label, pred, output_dict=True, zero_division=0)
    matrix = confusion_matrix(test.label, pred, labels=labels)
    confident = pipe.predict_proba(test.text).max(axis=1) >= THRESHOLD
    digest = hashlib.sha256(DATA.read_bytes()).hexdigest()
    version = "1.0-" + digest[:8]
    result = dict(
        version=version,
        labels=labels,
        size=len(df),
        distribution=df.label.value_counts().to_dict(),
        splits=df.split.value_counts().to_dict(),
        report=report,
        baseline=base,
        confusion=matrix.tolist(),
        validation_macro_f1=scores,
        selected_C=best,
        seed=SEED,
        sklearn=sklearn.__version__,
        sha256=digest,
        threshold=THRESHOLD,
        low_confidence=int((~confident).sum()),
        accepted_accuracy=float(
            np.mean(pred[confident] == test.label.to_numpy()[confident])
        )
        if confident.any()
        else None,
        emergency_recall=report["emergency"]["recall"],
        **stats,
    )
    (OUT / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    (OUT / "classification.txt").write_text(
        classification_report(test.label, pred, zero_division=0), encoding="utf8"
    )
    joblib.dump(pipe, ROOT / "models/intent.joblib", compress=3)
    plt.figure(figsize=(12, 10))
    sns.heatmap(
        matrix,
        annot=True,
        fmt="d",
        cmap="GnBu",
        xticklabels=labels,
        yticklabels=labels,
        cbar=False,
    )
    plt.xlabel("Predicted intent")
    plt.ylabel("True intent")
    plt.tight_layout()
    plt.savefig(OUT / "confusion.png", dpi=140)
    print(result["splits"], stats, scores)
    print((OUT / "classification.txt").read_text())


if __name__ == "__main__":
    train()
