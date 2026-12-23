"""Rebuild a small index when a FAQ changes. No patient records are indexed."""

from functools import lru_cache
from sklearn.feature_extraction.text import TfidfVectorizer


@lru_cache(maxsize=2)
def index(questions):
    vector = TfidfVectorizer(stop_words="english")
    return vector, vector.fit_transform(questions)


def answer(text, faqs):
    if not faqs:
        return None
    vector, matrix = index(tuple(f["question"] for f in faqs))
    scores = (matrix @ vector.transform([text]).T).toarray().ravel()
    if scores.max() >= 0.45:
        return faqs[scores.argmax()]["answer"]
