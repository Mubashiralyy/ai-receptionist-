"""Compare CPU text classifiers on the same frozen examples. No clinic data leaves the PC."""

import argparse
import json
import os
from time import perf_counter

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from .augment import OUT, SEED
from .corpus import ROOT, digest

DATA = OUT / "labeled_dataset.csv"
CACHE = ROOT.parent / ".local/distilbert"
META = OUT / "experiments.json"


def embed(lines):
    import onnxruntime as rt
    from .encoder import encoder
    from tokenizers import Tokenizer

    tag = CACHE / (digest(DATA)[:16] + ".npy")
    if tag.is_file():
        return np.load(tag, allow_pickle=False)
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    tokenizer = Tokenizer.from_file(str(CACHE / "tokenizer.json"))
    tokenizer.enable_truncation(64)
    tokenizer.enable_padding()
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    session = rt.InferenceSession(
        encoder(), opts, providers=["CPUExecutionProvider"]
    )
    order = np.argsort([len(t) for t in lines])
    out = np.empty((len(lines), 768), dtype=np.float32)
    for i in range(0, len(lines), 16):
        idx = order[i : i + 16]
        batch = tokenizer.encode_batch([lines[j] for j in idx])
        ids = np.asarray([t.ids for t in batch], dtype="int64")
        mask = np.asarray([t.attention_mask for t in batch], dtype="int64")
        features = session.run(None, {"input_ids": ids, "attention_mask": mask})[0]
        out[idx] = (features * mask[:, :, None]).sum(axis=1) / mask.sum(
            axis=1, keepdims=True
        )
        if i % 1600 == 0:
            print("DistilBERT encoded", i, len(lines), flush=True)
    out = normalize(out)
    np.save(tag, out, allow_pickle=False)
    return out


def score(est, x, y):
    start = perf_counter()
    pred = est.predict(x)
    report = classification_report(y, pred, zero_division=0, output_dict=True)
    return {
        "accuracy": report["accuracy"],
        "macro_f1": report["macro avg"]["f1-score"],
        "emergency_recall": report["emergency"]["recall"],
        "n": len(y),
        "batch_ms": round((perf_counter() - start) * 1000, 2),
    }


def run(bert=False):
    data = pd.read_csv(DATA, keep_default_na=False)
    old = joblib.load(ROOT / "models/intent-v2.joblib")
    train, val, test = (
        data.split.eq(k).to_numpy() for k in ("train", "validation", "test")
    )
    y = data.label.to_numpy()
    texts = data.text.to_numpy()
    weights = np.where(np.arange(len(data))[train] < old["metrics"]["size"], 1.0, 0.16)
    estimator = LogisticRegression(alpha=1 / 30, max_iter=300, random_state=SEED)
    stats = {
        "sha256": digest(DATA),
        "splits": data.split.value_counts().to_dict(),
        "size": len(data),
        "training_languages": data[train].language.value_counts().to_dict(),
        "models": {},
        "augmentation": len(data) - old["metrics"]["size"],
        "seed": SEED,
    }
    if bert:
        stats = json.loads(META.read_text())
        assert stats["sha256"] == digest(DATA)
        start = perf_counter()
        x = embed(texts)
        name = "Multilingual DistilBERT + logistic regression"
        fitted = estimator.fit(x[train], y[train], sample_weight=weights)
    else:
        base = old["pipeline"]
        stats["models"]["TF-IDF v2"] = {
            "train_rows": old["metrics"]["splits"]["train"],
            "validation": score(base, texts[val], y[val]),
            "test": score(base, texts[test], y[test]),
        }
        name = "Expanded TF-IDF"
        x = texts
        start = perf_counter()
        fitted = Pipeline(
            [
                (
                    "features",
                    FeatureUnion(
                        [
                            (
                                "words",
                                TfidfVectorizer(
                                    ngram_range=(1, 2), sublinear_tf=True, min_df=2
                                ),
                            ),
                            (
                                "chars",
                                TfidfVectorizer(
                                    analyzer="char_wb",
                                    ngram_range=(3, 5),
                                    sublinear_tf=True,
                                    min_df=2,
                                ),
                            ),
                        ],
                        transformer_weights={"words": 0.65, "chars": 1.0},
                    ),
                ),
                ("classifier", estimator),
            ]
        )
        fitted.fit(x[train], y[train], classifier__sample_weight=weights)
    elapsed = round(perf_counter() - start, 2)
    stats["models"][name] = {
        "train_rows": int(train.sum()),
        "fit_seconds": elapsed,
        "validation": score(fitted, x[val], y[val]),
        "test": score(fitted, x[test], y[test]),
    }
    print(name, stats["models"][name], flush=True)
    if not bert:
        # Only the text pipeline can be served directly on this CPU.
        features = fitted["features"].get_feature_names_out()
        stats["features"] = {
            label: [
                features[i].split("__", 1)[-1]
                for i in row.argsort()[::-1]
                if features[i].startswith("words__")
            ][:6]
            for label, row in zip(fitted.classes_, estimator.coef_, strict=True)
        }
        test_pred = fitted.predict(x[test])
        stats["confusion"] = confusion_matrix(
            y[test], test_pred, labels=fitted.classes_
        ).tolist()
        stats["labels"] = list(fitted.classes_)
        stats["report"] = classification_report(
            y[test], test_pred, zero_division=0, output_dict=True
        )
        new = stats["models"][name]["validation"]
        prev = stats["models"]["TF-IDF v2"]["validation"]
        stats["preferred"] = (
            name
            if new["macro_f1"] > prev["macro_f1"]
            and new["emergency_recall"] >= prev["emergency_recall"]
            else "TF-IDF v2"
        )
        print("Validation choice", stats["preferred"], flush=True)
        pending = ROOT / "models/expanded.pending.joblib"
        joblib.dump({"pipeline": fitted, "metrics": stats}, pending, compress=3)
        pending.replace(ROOT / "models/expanded.joblib")
    else:
        joblib.dump(estimator, CACHE / "classifier.joblib")
    tmp = META.with_suffix(".tmp")
    tmp.write_text(json.dumps(stats, indent=2, allow_nan=False) + "\n", encoding="utf8")
    tmp.replace(META)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bert", action="store_true")
    with threadpool_limits(limits=1):
        run(parser.parse_args().bert)
