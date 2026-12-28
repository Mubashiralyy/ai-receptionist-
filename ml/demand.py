"""Predict non-cancelled appointments per day and department using known calendar data."""

import csv
import hashlib
import math
from collections import Counter
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).parent
DATA = ROOT / "datasets/synthetic_appointments.csv"
MODEL = ROOT / "models/demand.joblib"


def capacity(doctors, day):
    result = Counter()
    for doc in doctors:
        plan = doc["schedule"].get(str(day.weekday()))
        if not plan or day.isoformat() in doc["leave_days"]:
            continue
        start, stop, pause, resume = plan
        size = doc["duration"]
        result[doc["specialty"]] += sum(
            t + size <= pause or t >= resume
            for t in range(start, stop - size + 1, size)
        )
    return result


# Fixed-date Pakistani calendar indicators, never interpreted as clinic closures.
FIXED_DATES = {(2, 5), (3, 23), (5, 1), (8, 14), (12, 25)}


def features(day, specialty, seats, labels, history=None):
    # All seven predictions use information available before the week starts.
    # Missing history is distinct from an observed zero.
    prior = (
        []
        if history is None
        else [
            history[day - timedelta(weeks=w), specialty]
            for w in range(1, 5)
            if (day - timedelta(weeks=w), specialty) in history
        ]
    )
    baseline = seats * 0.22
    recent = (sum(prior) + baseline * (4 - len(prior))) / 4
    weekday = day.weekday()
    phase = 2 * math.pi * day.timetuple().tm_yday / 365.25
    return [
        seats,
        seats * math.sin(phase),
        seats * math.cos(phase),
        seats * math.sin(2 * phase),
        seats * math.cos(2 * phase),
        seats * int((day.month, day.day) in FIXED_DATES),
        recent,
        (prior[0] - prior[-1]) if len(prior) == 4 else 0,
        *(seats * int(weekday == i) for i in range(7)),
        *(seats * int(specialty == s) for s in labels),
    ]


def estimate(estimator, x):
    return np.clip(estimator.predict(x), 0, np.asarray(x)[:, 0])


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def load_model(model_stamp, data_stamp):
    bundle = joblib.load(MODEL)
    if fingerprint(DATA) != bundle["report"]["sha256"]:
        raise ValueError("Demand dataset does not match the model.")
    return bundle


def active():
    return load_model(MODEL.stat().st_mtime_ns, DATA.stat().st_mtime_ns)


def forecast(bundle, start, doctors, booked, history=None):
    labels = bundle["labels"]
    rows = []
    week = [start + timedelta(days=i) for i in range(7)]
    for day in week:
        seats = capacity(doctors, day)
        for label in labels:
            rows.append((day, label, seats[label]))
    predictions = estimate(
        bundle["model"], [features(*row, labels, history) for row in rows]
    )
    candidate = bundle.get("challenger")
    comparison = (
        estimate(candidate, [features(*row, labels, history) for row in rows])
        if candidate is not None
        else None
    )
    days = []
    departments = Counter()
    for day in week:
        parts = [
            (label, count, float(y))
            for (d, label, count), y in zip(rows, predictions, strict=True)
            if d == day
        ]
        total = round(sum(p[2] for p in parts))
        # Largest remainders keep the displayed department and day totals consistent.
        values = {label: math.floor(y) for label, _, y in parts}
        for label, _, _ in sorted(parts, key=lambda p: p[2] % 1, reverse=True)[
            : total - sum(values.values())
        ]:
            values[label] += 1
        departments.update(values)
        days.append(
            {
                "date": day.isoformat(),
                "forecast": total,
                "alternative": round(
                    sum(
                        float(y)
                        for (d, _, _), y in zip(rows, comparison, strict=True)
                        if d == day
                    )
                )
                if comparison is not None
                else None,
                "booked": booked.get(day, 0),
                "capacity": sum(p[1] for p in parts),
                "departments": values,
            }
        )
    return {
        "days": days,
        "departments": dict(departments.most_common()),
        "unmodeled": sorted({d["specialty"] for d in doctors} - set(labels)),
        "report": bundle["report"],
        "history_days": len({d for d, _ in (history or {})}),
    }


def booking_rows(path=DATA):
    with path.open(encoding="utf8", newline="") as f:
        yield from csv.DictReader(f)
