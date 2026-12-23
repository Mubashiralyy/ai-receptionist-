import shutil

import pytest

from ml import inference, laboratory


def test_automatic_model_reload_and_reject_mismatched_examples(tmp_path, monkeypatch):
    root = inference.ROOT
    paths = [
        "models/intent.joblib",
        "evaluation/metrics.json",
        "evaluation/splits.csv",
        "evaluation/v2/labeled_dataset.csv",
    ]
    for name in paths:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, tmp_path / name)
    monkeypatch.setattr(inference, "ROOT", tmp_path)
    monkeypatch.setattr(laboratory, "ROOT", tmp_path)
    first = laboratory.evaluation()[0]
    assert first["size"] == 700
    shutil.copyfile(
        root / "models/intent-v2.joblib", tmp_path / "models/intent-v2.joblib"
    )
    current = laboratory.evaluation()[0]
    assert current["size"] > first["size"]
    assert current["version"] == inference.predict("clinic hours")["model"]
    (tmp_path / "evaluation/v2/labeled_dataset.csv").write_text("changed")
    with pytest.raises(ValueError, match="does not match"):
        laboratory.evaluation()
