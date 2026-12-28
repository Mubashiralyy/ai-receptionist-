import csv
from ml.inference import metrics, ROOT, predict


def test_split():
    groups = {}
    seen = set()
    with (ROOT / "evaluation/splits.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            assert groups.setdefault(r["family"], r["split"]) == r["split"]
            assert r["text"] not in seen
            seen.add(r["text"])
    assert len(seen) == 700
    assert len(metrics()["labels"]) == 14
    assert predict("zzzzxq")["low"]


def test_expanded_corpus():
    from ml.training.corpus import corpus, digest, EVAL, OUT
    import json

    report = metrics()
    if report["version"].startswith("4."):
        import pandas as pd

        frame = pd.read_csv(ROOT / "evaluation/v4/labeled_dataset.csv",
                            keep_default_na=False)
        assert report["sha256"] == digest(ROOT / "evaluation/v4/labeled_dataset.csv")
        assert report["size"] == len(frame) > 1806
        assert frame["split"].value_counts().to_dict() == report["splits"]
        assert frame.groupby("family").split.nunique().eq(1).all()
        # Held-out test stays balanced across labels.
        counts = frame[frame.split == "test"].groupby("label").size()
        assert counts.nunique() == 1 and len(counts) == 14
        return
    frame = corpus()
    assert report["sha256"] == digest(OUT / "labeled_dataset.csv")
    assert report["size"] == len(frame) == 1806
    assert frame["split"].value_counts().to_dict() == report["splits"]
    assert report["splits"] == dict(
        train=1255, validation=215, historical_test=140, test=196
    )
    original = json.loads((EVAL / "metrics.json").read_text())
    assert (
        report["comparison"]["v1"]["historical"]["accuracy"]
        == original["report"]["accuracy"]
    )
    assert frame[frame.split == "test"].groupby("label").size().eq(14).all()
    assert frame.groupby("family").split.nunique().eq(1).all()
    assert not any(pair["crossing"] or pair["exact"] for pair in report["near_pairs"])


def test_live_classifier_matches_held_out_predictions():
    import pandas as pd
    import numpy as np
    from ml.inference import pipeline
    from ml.training.corpus import OUT

    report = metrics()
    if report["version"].startswith("4."):
        frame = pd.read_csv(ROOT / "evaluation/v4/labeled_dataset.csv",
                            keep_default_na=False)
        for split, name in [("test", "fresh"), ("historical_test", "historical")]:
            subset = frame[frame.split == split]
            correct = int((pipeline().predict(subset.text) == subset.label).sum())
            assert correct == report["comparison"]["v4"][name]["correct"]
        assert sum(map(sum, report["confusion"])) == report["splits"]["test"]
        return
    rows = pd.read_csv(OUT / "predictions.csv", keep_default_na=False)
    actual = pipeline().predict(rows.text)
    assert np.array_equal(rows.v2.to_numpy(), actual)
    for split, name in [("test", "fresh"), ("historical_test", "historical")]:
        subset = rows[rows.split == split]
        assert (subset.v2 == subset.label).sum() == metrics()["comparison"]["v2"][name][
            "correct"
        ]
    assert sum(map(sum, metrics()["confusion"])) == 196
