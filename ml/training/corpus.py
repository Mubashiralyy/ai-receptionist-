"""Build v2 with explicit labels and unchanged v1 partitions."""

import hashlib
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets"
EVAL = ROOT / "evaluation"
OUT = EVAL / "v2"
SPLIT_HASH = "793a2836b56c469ea39280e9ed18af2ce551d1014ba30dc87d6d373402428baa"


def digest(path):
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def normalize(s):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", s).casefold()))


def corpus():
    old_path = EVAL / "splits.csv"
    if digest(old_path) != SPLIT_HASH:
        raise ValueError("Original split does not match the frozen study")
    legacy = pd.read_csv(old_path, keep_default_na=False)
    legacy["label"] = legacy.family.str.split("/").str[0]
    legacy["language"] = "Unmarked (v1)"
    legacy.loc[legacy.split == "test", "split"] = "historical_test"
    parts = [legacy]
    for file, splits in [
        ("expansion.csv", {"train", "validation"}),
        ("fresh_test.csv", {"test"}),
    ]:
        frame = pd.read_csv(DATA / file, keep_default_na=False)
        if (
            set(frame.split) != splits
            or set(frame.label) != set(legacy.label)
            or not frame.language.isin(["English", "Roman Urdu or mixed"]).all()
            or any(
                not fam.startswith("v2/" + lab + "/")
                for fam, lab in zip(frame.family, frame.label)
            )
        ):
            raise ValueError(f"Invalid annotations in {file}")
        parts.append(frame)
    df = pd.concat(parts, ignore_index=True)
    if df.groupby("family").split.nunique().max() != 1 or df.isna().any().any():
        raise ValueError("Incomplete row or family spans multiple partitions")
    return df[["text", "label", "language", "family", "split"]]


def overlaps(df):
    """Conservative edit and token overlap screen, including across labels."""
    keys = [normalize(s) for s in df.text]
    counts = [Counter(s) for s in keys]
    tokens = [set(s.split()) for s in keys]
    pairs = []
    for i, j in combinations(range(len(keys)), 2):
        a, b = keys[i], keys[j]
        if not a or not b:
            raise ValueError("Empty example")
        identical = a == b
        same_terms = len(tokens[i]) >= 3 and tokens[i] == tokens[j]
        threshold = 0.90 * (len(a) + len(b)) / 2
        similar = False
        if min(len(a), len(b)) >= threshold:
            matches = sum(min(n, counts[j][k]) for k, n in counts[i].items())
            if matches >= threshold:
                similar = SequenceMatcher(None, a, b).ratio() >= 0.90
        if identical or similar or same_terms:
            x, y = df.iloc[i], df.iloc[j]
            pairs.append(
                dict(
                    first=x.text,
                    second=y.text,
                    exact=identical,
                    crossing=x.split != y.split,
                    conflict=x.label != y.label,
                )
            )
    return pairs


if __name__ == "__main__":
    df = corpus()
    print(pd.crosstab(df.label, df.split))
    for pair in overlaps(df):
        print(pair)
