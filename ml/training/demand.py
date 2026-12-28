"""Rebuild the separate fictional appointment archive and select on past weeks only."""

import argparse
import csv
import json
import math
import random
from collections import Counter
from datetime import date, timedelta

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import make_pipeline
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor

from backend.scripts.seed import DOCTORS, SPECIALTIES
from ml.demand import (
    DATA,
    MODEL,
    ROOT,
    booking_rows,
    capacity,
    estimate,
    features,
    fingerprint,
)

SEED = 47
START = date(2023, 12, 28)
DAYS = 1092
VALIDATION = 84
TEST = 84
LABELS = [s[0] for s in SPECIALTIES]
ROSTER = [
    {
        "specialty": LABELS[doc[1] - 1],
        "duration": 30,
        "leave_days": [],
        "schedule": {
            str(day): [540 + (i % 3) * 60, 1080, 780, 840]
            for day in range(6)
            if day != 5 or i % 4 != 2
        },
    }
    for i, doc in enumerate(DOCTORS)
]


def generate(path):
    rng = random.Random(SEED)
    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            ["date", "time", "department", "synthetic_doctor", "status", "split"]
        )
        for i in range(DAYS):
            day = START + timedelta(days=i)
            split = partition(i)
            weekday = [1.32, 1.0, 0.85, 1.04, 1.18, 0.83, 0][day.weekday()]
            season = 1 + 0.14 * math.sin(2 * math.pi * day.timetuple().tm_yday / 365.25)
            noise = rng.uniform(0.88, 1.12)
            for j, doc in enumerate(ROSTER):
                plan = doc["schedule"].get(str(day.weekday()))
                if not plan:
                    continue
                start, stop, pause, resume = plan
                for t in range(start, stop, 30):
                    if pause <= t < resume:
                        continue
                    peak = 1.15 if t < 720 else 0.92 if t < 1020 else 1.06
                    p = (
                        0.245
                        * weekday
                        * season
                        * noise
                        * peak
                        * (0.88 + 0.08 * (j % 5))
                    )
                    if rng.random() < p:
                        status = rng.choices(
                            ["Completed", "Cancelled", "No-show"], [84, 10, 6]
                        )[0]
                        writer.writerow(
                            [
                                day,
                                f"{t // 60:02d}:{t % 60:02d}",
                                doc["specialty"],
                                f"S{j + 1:02d}",
                                status,
                                split,
                            ]
                        )


def partition(i):
    if i < DAYS - VALIDATION - TEST:
        return "train"
    return "validation" if i < DAYS - TEST else "test"


def matrix(path):
    counts = Counter()
    split_rows = Counter()
    hours = Counter()
    status = Counter()
    seen = set()
    for row in booking_rows(path):
        day = date.fromisoformat(row["date"])
        index = (day - START).days
        slot = (day, row["synthetic_doctor"], row["time"])
        if (
            slot in seen
            or not 0 <= index < DAYS
            or partition(index) != row["split"]
            or row["department"] not in LABELS
            or row["status"] not in {"Completed", "No-show", "Cancelled"}
        ):
            raise ValueError("Invalid synthetic booking or partition")
        seen.add(slot)
        split_rows[row["split"]] += 1
        status[row["status"]] += 1
        if row["status"] != "Cancelled":
            counts[day, row["department"]] += 1
            if row["split"] == "train":
                hours[row["time"]] += 1
    dates = [START + timedelta(days=i) for i in range(DAYS)]
    x, y = [], []
    history = {(d, label): counts[d, label] for d in dates for label in LABELS}
    for day in dates:
        seats = capacity(ROSTER, day)
        for label in LABELS:
            x.append(features(day, label, seats[label], LABELS, history))
            y.append(counts[day, label])
    meta = {
        "rows": len(seen),
        "status": dict(status),
        "split_rows": dict(split_rows),
        "peak_times": hours.most_common(5),
        "splits": {},
    }
    for split in ("train", "validation", "test"):
        days = [d for i, d in enumerate(dates) if partition(i) == split]
        meta["splits"][split] = {
            "from": str(days[0]),
            "to": str(days[-1]),
            "days": len(days),
        }
    return np.asarray(x), np.asarray(y), dates, meta


def daily(y):
    return y.reshape(-1, len(LABELS)).sum(axis=1)


def scores(actual, pred):
    truth, est = daily(actual), daily(pred)
    return {
        "mae": float(mean_absolute_error(truth, est)),
        "rmse": float(root_mean_squared_error(truth, est)),
        "r2": float(r2_score(truth, est)),
        "department_mae": float(mean_absolute_error(actual, pred)),
    }


def train():
    x, y, dates, report = matrix(DATA)
    left = (DAYS - VALIDATION - TEST) * len(LABELS)
    right = (DAYS - TEST) * len(LABELS)
    models = {
        "Linear regression": LinearRegression(),
        "Random forest": RandomForestRegressor(
            n_estimators=80,
            max_depth=9,
            min_samples_leaf=12,
            n_jobs=1,
            random_state=SEED,
        ),
        "XGBoost": XGBRegressor(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.065,
            n_jobs=1,
            random_state=SEED,
        ),
    }
    # Compare against the previous feature set on the same validation weeks.
    old_columns = [0, 1, 2, *range(8, x.shape[1])]
    models["XGBoost · original calendar"] = make_pipeline(
        ColumnTransformer([("calendar", "passthrough", old_columns)]),
        clone(models["XGBoost"]),
    )
    validation = {}
    for name, model in models.items():
        model.fit(x[:left], y[:left])
        validation[name] = scores(y[left:right], estimate(model, x[left:right]))
    winner = min(validation, key=lambda n: validation[n]["mae"])
    # The selected estimator is frozen before inspecting any test targets.
    fitted = models[winner]
    predictions = estimate(fitted, x[right:])
    # Absolute model response to permuting each group in validation weeks.
    # Normalize the magnitudes so the comparison works across model families.
    weights = {}
    rng = np.random.default_rng(SEED)
    baseline = estimate(fitted, x[left:right])
    for name, cols in {
        "Capacity": [0],
        "Season": [1, 2, 3, 4],
        "Fixed holidays": [5],
        "Recent demand": [6, 7],
        "Weekday": list(range(8, 15)),
        "Department": list(range(15, x.shape[1])),
    }.items():
        changed = x[left:right].copy()
        changed[:, cols] = changed[rng.permutation(len(changed))][:, cols]
        weights[name] = float(np.mean(abs(estimate(fitted, changed) - baseline)))
    total = sum(weights.values()) or 1
    challenger = min(
        (key for key in validation if "original" not in key),
        key=lambda key: validation[key]["mae"],
    )
    report.update(
        challenger=challenger,
        challenger_test=scores(y[right:], estimate(models[challenger], x[right:])),
        sensitivity={name: value / total for name, value in weights.items()},
        selected=winner,
        uses_history=winner != "XGBoost · original calendar",
        validation=validation,
        test=scores(y[right:], predictions),
        seed=SEED,
        sha256=fingerprint(DATA),
        synthetic=True,
        version="demand-2.0-" + fingerprint(DATA)[:8],
    )
    report["history"] = [
        {"date": str(d), "actual": int(a), "predicted": round(float(p), 2)}
        for d, a, p in zip(
            dates[-TEST:], daily(y[right:]), daily(predictions), strict=True
        )
    ]
    path = ROOT / "evaluation/demand"
    path.mkdir(exist_ok=True, parents=True)
    (path / "metrics.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
    MODEL.parent.mkdir(exist_ok=True, parents=True)
    tmp = MODEL.with_suffix(".pending.joblib")
    joblib.dump(
        {
            "model": fitted,
            "challenger": models[challenger],
            "labels": LABELS,
            "report": report,
        },
        tmp,
        compress=3,
    )
    tmp.replace(MODEL)
    print(
        "Synthetic bookings", report["rows"], "winner", winner, "test", report["test"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--generate", action="store_true", help="Create a synthetic archive when absent"
    )
    args = parser.parse_args()
    if args.generate:
        tmp = DATA.with_suffix(".generated.tmp")
        generate(tmp)
        if DATA.exists() and fingerprint(DATA) != fingerprint(tmp):
            raise SystemExit("Existing booking data differs. Preserved the original.")
        tmp.replace(DATA)
    with threadpool_limits(limits=1):
        train()
