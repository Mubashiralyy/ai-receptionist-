import json
from functools import lru_cache
from pathlib import Path

import joblib

ROOT = Path(__file__).parent


def signature(path):
    info = path.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns


def active():
    # Trainers publish pipeline + report bundles by atomic replacement.
    # Prefer the newest trained bundle present on this machine.
    for name in ("intent-v4.joblib", "intent-v2.joblib"):
        bundle = ROOT / "models" / name
        if bundle.exists():
            return _load(bundle, signature(bundle))
    legacy = ROOT / "models/intent.joblib"
    return _load(legacy, signature(legacy), signature(ROOT / "evaluation/metrics.json"))


@lru_cache(maxsize=1)
def _load(path, model_stamp, legacy_stamp=None):
    # Only trusted, locally trained Joblib files are loaded.
    if legacy_stamp is None:
        bundle = joblib.load(path)
        model, report = bundle["pipeline"], bundle["metrics"]
    else:
        model = joblib.load(path)
        report = json.loads(
            (ROOT / "evaluation/metrics.json").read_text(encoding="utf8")
        )
    if list(model.classes_) != report["labels"]:
        raise RuntimeError("Classifier and report labels disagree.")
    return model, report


def metrics():
    return active()[1]


def pipeline():
    return active()[0]


def predict(text):
    model, report = active()
    scores = model.predict_proba([text])[0]
    top = [
        {"intent": str(model.classes_[i]), "confidence": float(scores[i])}
        for i in scores.argsort()[::-1][:3]
    ]
    return {
        **top[0],
        "alternatives": top[1:],
        "margin": top[0]["confidence"] - top[1]["confidence"],
        "low": top[0]["confidence"] < report["threshold"],
        "model": report["version"],
    }
