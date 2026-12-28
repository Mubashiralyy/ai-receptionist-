"""Train intent classifier v4 on the v2 corpus plus the v4 expansion.

Same laptop-light architecture (TF-IDF word+char features, logistic
regression). Synthetic data only; test partitions (v2 fresh, v2 historical,
v4 fresh) are never trained on and never used for model selection.
Model selection uses validation macro F1 only.

Run from repository root: python -m ml.training.train_v4
Writes ml/models/intent-v4.joblib (gitignored) and ml/evaluation/v4/*.
"""

import os

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(var, "1")

import hashlib
import json
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from threadpoolctl import threadpool_limits

from .corpus import DATA, EVAL, ROOT, corpus, digest, normalize
from .expand import candidate, evaluate
from .train import SEED, THRESHOLD, plt, sns

OUT = EVAL / "v4"


def load_all():
    base = corpus()  # v2: train/validation/test/historical_test, frozen
    parts = [base]
    for file in ("expansion_v4.csv", "fresh_test_v4.csv"):
        frame = pd.read_csv(DATA / file, keep_default_na=False)
        parts.append(frame)
    df = pd.concat(parts, ignore_index=True)
    if df.groupby("family").split.nunique().max() != 1:
        raise ValueError("Family spans multiple partitions")
    return df


def overlap_screen(df):
    """Exact / same-token-set / near-duplicate screen across splits."""
    keys = [normalize(s) for s in df.text]
    by_key = defaultdict(list)
    by_tokens = defaultdict(list)
    for i, key in enumerate(keys):
        by_key[key].append(i)
        tokens = frozenset(key.split())
        if len(tokens) >= 3:
            by_tokens[tokens].append(i)
    problems = []
    for group in list(by_key.values()) + list(by_tokens.values()):
        for a in group:
            for b in group:
                if a < b and df.split[a] != df.split[b]:
                    problems.append((df.text[a], df.text[b], "exact/tokens"))
    # Near duplicates: only pairs sharing a token, similar length, test vs rest.
    test_idx = [i for i in range(len(df)) if df.split[i] in ("test", "historical_test")]
    token_index = defaultdict(list)
    for i, key in enumerate(keys):
        if df.split[i] in ("train", "validation"):
            for token in set(key.split()):
                token_index[token].append(i)
    checked = set()
    for i in test_idx:
        candidates = set()
        for token in set(keys[i].split()):
            candidates.update(token_index.get(token, []))
        for j in candidates:
            if (i, j) in checked:
                continue
            checked.add((i, j))
            a, b = keys[i], keys[j]
            if min(len(a), len(b)) < 0.9 * max(len(a), len(b)):
                continue
            if SequenceMatcher(None, a, b).ratio() >= 0.90:
                problems.append((df.text[i], df.text[j], "near"))
    return problems


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / "models").mkdir(exist_ok=True)
    df = load_all()
    problems = overlap_screen(df)
    if problems:
        for p in problems[:20]:
            print("OVERLAP", p)
        raise ValueError(f"{len(problems)} cross-split overlaps; review before fitting")
    train = df[df.split == "train"]
    validation = df[df.split == "validation"]
    test = df[df.split == "test"]
    historical = df[df.split == "historical_test"]
    labels = sorted(df.label.unique())

    grid = []
    for features in ("original", "unigrams", "words_and_short_chars",
                     "char_weighted", "spoken", "balanced"):
        for c in (1, 5, 20, 60):
            pipe = candidate(c, features).fit(train.text, train.label)
            score = float(f1_score(validation.label, pipe.predict(validation.text),
                                   average="macro"))
            grid.append({"features": features, "C": c, "validation_macro_f1": score})
            print(features, c, round(score, 4), flush=True)
    best = max(grid, key=lambda x: x["validation_macro_f1"])
    chosen = candidate(best["C"], best["features"]).fit(train.text, train.label)
    print("Selected using validation only", best, flush=True)

    # Internal sanity comparison only (not a selection criterion): previous
    # recipe trained on the v2 train split alone.
    v2_train = train[~train.family.str.startswith("v4/")]
    previous = candidate(60, "char_weighted").fit(v2_train.text, v2_train.label)

    scores = {}
    for name, estimator in (("v4", chosen), ("previous", previous)):
        scores[name] = {
            "fresh": evaluate(estimator, test, labels)[0],
            "historical": evaluate(estimator, historical, labels)[0],
            "validation": evaluate(estimator, validation, labels)[0],
        }
    stats, report, pred, _ = evaluate(chosen, test, labels)
    matrix = confusion_matrix(test.label, pred, labels=labels)

    df.to_csv(OUT / "labeled_dataset.csv", index=False, lineterminator="\n")
    dataset_hash = digest(OUT / "labeled_dataset.csv")
    version = "4.0-" + dataset_hash[:8]

    # Inference speed / size sanity on this machine.
    sample = list(test.text[:200])
    start = time.perf_counter()
    for text in sample:
        chosen.predict_proba([text])
    per_call_ms = (time.perf_counter() - start) / len(sample) * 1000

    result = dict(
        version=version,
        labels=labels,
        size=len(df),
        sha256=dataset_hash,
        seed=SEED,
        distribution=df.label.value_counts().to_dict(),
        splits=df.split.value_counts().to_dict(),
        report=report,
        confusion=matrix.tolist(),
        threshold=THRESHOLD,
        sklearn=sklearn.__version__,
        selected_C=best["C"],
        selected_features=best["features"],
        validation_grid=grid,
        comparison=scores,
        dataset="v4/labeled_dataset.csv",
        languages=df.language.value_counts().to_dict(),
        inference_ms_per_call=round(per_call_ms, 3),
        synthetic=True,
        **stats,
    )
    (OUT / "metrics.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    (OUT / "classification.txt").write_text(
        classification_report(test.label, pred, labels=labels, zero_division=0, digits=4),
        encoding="utf8",
    )
    fig, ax = plt.subplots(figsize=(12, 10))
    sns.heatmap(matrix, annot=True, fmt="d", xticklabels=labels, yticklabels=labels,
                ax=ax, cmap="GnBu", cbar=False)
    ax.set(title=f"MediCare intent classifier {version} · Held-out synthetic test (n={len(test)})",
           xlabel="Predicted intent", ylabel="True intent")
    fig.tight_layout()
    fig.savefig(OUT / "confusion.png", dpi=140)
    plt.close(fig)

    target = ROOT / "models/intent-v4.joblib"
    temporary = target.with_suffix(".pending.joblib")
    joblib.dump({"pipeline": chosen, "metrics": result}, temporary, compress=3)
    temporary.replace(target)
    print("version", version, "size", len(df), "splits", result["splits"])
    print("model MB", round(target.stat().st_size / 1e6, 2),
          "inference ms/call", result["inference_ms_per_call"])
    print(json.dumps(scores, indent=2))
    print((OUT / "classification.txt").read_text())


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
