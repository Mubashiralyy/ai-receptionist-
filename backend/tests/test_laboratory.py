from collections import Counter

from fastapi.testclient import TestClient

from backend.app.main import app


def test_measured_lab_and_usage(client):
    with TestClient(app) as guest:
        assert guest.get("/api/lab/dataset").status_code == 401
    lab = client.get("/api/lab").json()
    data = client.get("/api/lab/dataset").json()
    records = data["examples"]
    assert data["version"] == lab["version"]
    assert len(records) == lab["size"]
    assert Counter(r["split"] for r in records) == lab["splits"]
    assert lab["original_size"] == 700
    assert lab["original_train"] == 415
    for split, result in lab["results"].items():
        test = [r for r in records if r["split"] == split]
        assert sum(r["prediction"] == r["label"] for r in test) == result["correct"]
        assert len(test) == result["n"]
    assert all(
        "prediction" not in r for r in records if r["split"] in ("train", "validation")
    )
    assert (
        lab["report"]["accuracy"]
        == lab["results"]["test"]["correct"] / lab["splits"]["test"]
    )
    item = client.post(
        "/api/lab", json={"text": "How much is the consultation?"}
    ).json()
    assert item["model"] == lab["version"]
    latest = client.get("/api/lab").json()
    assert latest["usage"]["predictions"] == lab["usage"]["predictions"] + 1
    assert latest["results"] == lab["results"]
