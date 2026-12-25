"""Reproduce the expanded intent experiment. No database or provider calls."""

import os

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(var, "1")

import json

import joblib
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from threadpoolctl import threadpool_limits

from .corpus import DATA, EVAL, OUT, ROOT, corpus, digest, overlaps
from .train import SEED, THRESHOLD, model, plt, sns


def evaluate(estimator, frame, labels):
    probabilities = estimator.predict_proba(frame.text)
    pred = estimator.classes_[probabilities.argmax(axis=1)]
    confidence = probabilities.max(axis=1)
    accepted = confidence >= THRESHOLD
    correct = pred == frame.label.to_numpy()
    report = classification_report(
        frame.label, pred, labels=labels, output_dict=True, zero_division=0
    )
    stats = {
        "n": len(frame),
        "correct": int(correct.sum()),
        "accuracy": report["accuracy"],
        "macro_f1": report["macro avg"]["f1-score"],
        "emergency_recall": report["emergency"]["recall"],
        "emergency_false_negatives": int(
            ((frame.label == "emergency") & ~correct).sum()
        ),
        "low_confidence": int((~accepted).sum()),
        "accepted_accuracy": float(correct[accepted].mean())
        if accepted.any()
        else None,
    }
    return stats, report, pred, confidence


def candidate(c, features):
    pipe = model(c)
    if features == "words_and_short_chars":
        pipe.set_params(
            features__words__ngram_range=(1, 1), features__chars__ngram_range=(2, 5)
        )
    elif features == "unigrams":
        pipe.set_params(features__words__ngram_range=(1, 1))
    elif features == "char_weighted":
        pipe.set_params(features__transformer_weights={"words": 0.65, "chars": 1.0})
    elif features == "spoken":
        pipe.set_params(
            features__chars__ngram_range=(2, 6), features__words__binary=True
        )
    elif features == "balanced":
        pipe.set_params(
            classifier__class_weight="balanced", features__words__ngram_range=(1, 1)
        )
    return pipe


def frozen_inputs():
    OUT.mkdir(parents=True, exist_ok=True)
    df = corpus()
    paths = [EVAL / "splits.csv", DATA / "expansion.csv", DATA / "fresh_test.csv"]
    fingerprints = {path.name: digest(path) for path in paths}
    lock = OUT / "inputs.json"
    if lock.exists() and fingerprints != json.loads(lock.read_text()):
        raise ValueError("Input changed. Use a separately versioned experiment.")
    pairs = overlaps(df)
    if any(x["exact"] or x["crossing"] or x["conflict"] for x in pairs):
        raise ValueError("Unresolved corpus overlap. Review before fitting.")
    if not lock.exists():
        lock.write_text(json.dumps(fingerprints, indent=2) + "\n", encoding="utf8")
    df.to_csv(OUT / "labeled_dataset.csv", index=False, lineterminator="\n")
    return df, pairs, digest(OUT / "labeled_dataset.csv")


def select(train, validation):
    grid = []
    for features in (
        "original",
        "unigrams",
        "words_and_short_chars",
        "char_weighted",
        "spoken",
        "balanced",
    ):
        for c in (1, 5, 20, 60):
            pipe = candidate(c, features).fit(train.text, train.label)
            pred = pipe.predict(validation.text)
            score = float(f1_score(validation.label, pred, average="macro"))
            grid.append({"features": features, "C": c, "validation_macro_f1": score})
            print(features, c, round(score, 4), flush=True)
    best = max(grid, key=lambda x: x["validation_macro_f1"])
    chosen = candidate(best["C"], best["features"]).fit(train.text, train.label)
    return chosen, best, grid


def run():
    df, pairs, dataset_hash = frozen_inputs()
    train = df[df.split == "train"]
    validation = df[df.split == "validation"]
    original = json.loads((EVAL / "metrics.json").read_text())
    previous = ROOT / "models/intent.joblib"
    if not previous.exists():
        raise FileNotFoundError("Reproduce v1 first with python -m ml.training.train")
    v1 = joblib.load(previous)
    labels = list(v1.classes_)
    if labels != original["labels"] or set(labels) != set(df.label):
        raise ValueError("Class mismatch")
    # No selection uses either test partition. Hold the confidence cutoff fixed.
    chosen, best, grid = select(train, validation)
    fixed = model(original["selected_C"]).fit(train.text, train.label)
    models = {"v1": v1, "more_data_same_settings": fixed, "v2": chosen}
    scores = {}
    for name, estimator in models.items():
        scores[name] = {"validation": evaluate(estimator, validation, labels)[0]}
    print("Selected using validation only", best, flush=True)
    test = df[df.split == "test"]
    historical = df[df.split == "historical_test"]
    detail = df[df.split.isin(["test", "historical_test"])].copy()
    for name, estimator in models.items():
        for key, frame in [
            ("fresh", test),
            ("historical", historical),
            *test.groupby("language"),
        ]:
            stats, report, pred, confidence = evaluate(estimator, frame, labels)
            scores[name][key] = stats
            if key in ("historical", "fresh"):
                detail.loc[frame.index, name] = pred
                detail.loc[frame.index, name + "_confidence"] = confidence
                if key == "fresh" and name == "v2":
                    final_report = report
                    final_pred = pred
    if scores["v1"]["historical"]["accuracy"] != original["report"]["accuracy"]:
        raise ValueError("The v1 comparison no longer reproduces its recorded result")
    majority = DummyClassifier(strategy="most_frequent").fit(
        train.text.to_frame(), train.label
    )
    baseline = classification_report(
        test.label,
        majority.predict(test.text.to_frame()),
        labels=labels,
        output_dict=True,
        zero_division=0,
    )
    matrix = confusion_matrix(test.label, final_pred, labels=labels)
    detail.to_csv(OUT / "predictions.csv", index=False, float_format="%.6f")
    version = "2.1-" + dataset_hash[:8]
    result = dict(
        version=version,
        labels=labels,
        size=len(df),
        sha256=dataset_hash,
        seed=SEED,
        distribution=df.label.value_counts().to_dict(),
        splits=df.split.value_counts().to_dict(),
        report=final_report,
        confusion=matrix.tolist(),
        threshold=THRESHOLD,
        sklearn=sklearn.__version__,
        selected_C=best["C"],
        selected_features=best["features"],
        validation_grid=grid,
        baseline=baseline,
        comparison=scores,
        near_pairs=pairs,
        removed=0,
        previous_version=original["version"],
        **scores["v2"]["fresh"],
    )
    (OUT / "metrics.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf8"
    )
    (OUT / "classification.txt").write_text(
        classification_report(
            test.label, final_pred, labels=labels, zero_division=0, digits=4
        ),
        encoding="utf8",
    )
    fig, ax = plt.subplots(figsize=(12, 10))
    sns.heatmap(
        matrix,
        annot=True,
        fmt="d",
        xticklabels=labels,
        yticklabels=labels,
        ax=ax,
        cmap="GnBu",
        cbar=False,
    )
    ax.set(
        title=f"MediCare intent classifier {version} · Fresh synthetic test (n={len(test)})",
        xlabel="Predicted intent",
        ylabel="True intent",
    )
    fig.tight_layout()
    fig.savefig(OUT / "confusion.png", dpi=140)
    plt.close(fig)
    target = ROOT / "models/intent-v2.joblib"
    temporary = target.with_suffix(".pending.joblib")
    joblib.dump({"pipeline": chosen, "metrics": result}, temporary, compress=3)
    temporary.replace(target)
    print(json.dumps(scores, indent=2))
    print((OUT / "classification.txt").read_text())


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
