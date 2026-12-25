from datetime import date

from fastapi.testclient import TestClient

from backend.app import intent
from backend.app.database import settings
from backend.app.main import app
from ml import demand
from ml.training.demand import LABELS, TEST, matrix, scores


def test_reproduce_test_scores_and_splits():
    bundle = demand.active()
    report = bundle["report"]
    x, y, _, meta = matrix(demand.DATA)
    rows = TEST * len(LABELS)
    metrics = scores(y[-rows:], demand.estimate(bundle["model"], x[-rows:]))
    assert metrics == report["test"]
    assert meta["rows"] == report["rows"] == sum(report["split_rows"].values())
    assert 20000 <= report["rows"] <= 50000
    phases = report["splits"]
    assert phases["train"]["to"] < phases["validation"]["from"]
    assert phases["validation"]["to"] < phases["test"]["from"]
    assert report["selected"] == min(
        report["validation"], key=lambda n: report["validation"][n]["mae"]
    )
    assert len(report["history"]) == TEST


def test_forecasts(client):
    with TestClient(app) as guest:
        for path in ("", "/dataset"):
            assert guest.get("/api/lab/demand" + path).status_code == 401
    data = client.get("/api/lab/demand").json()
    assert data["report"]["synthetic"]
    assert len(data["days"]) == 7
    for day in data["days"]:
        assert sum(day["departments"].values()) == day["forecast"]
        assert 0 <= day["forecast"] <= day["capacity"]
        if date.fromisoformat(day["date"]).weekday() == 6:
            assert day["forecast"] == 0
    assert sum(data["departments"].values()) == sum(
        day["forecast"] for day in data["days"]
    )
    assert client.get("/api/lab/demand/dataset").content == demand.DATA.read_bytes()


def test_close_actions_are_clarified(monkeypatch):
    monkeypatch.setattr(
        intent,
        "predict",
        lambda _: {
            "intent": "book_appointment",
            "model": "test",
            "confidence": 0.49,
            "low": False,
            "margin": 0.06,
            "alternatives": [{"intent": "cancel_appointment"}],
        },
    )
    assert intent.classify({}, "Book a visit") == "clarify_action"


def test_deepgram_phone_turn_does_not_call_groq(client, monkeypatch):
    from backend.app import calls

    def fail(*args):
        raise AssertionError("Groq should not be involved in a Deepgram call")

    monkeypatch.setattr(calls, "finish", fail)
    headers = {"x-voice-key": settings.voice_secret, "x-phone-provider": "deepgram"}
    initial = client.post("/api/calls", headers=headers).json()
    path = "/api/calls/" + initial["id"]
    reply = client.post(
        path, headers=headers, json={"turn": 1, "text": "I want to book an appointment"}
    ).json()
    assert reply["prediction"]["intent"] == "book_appointment"
    assert "reason" in reply["reply"] and not reply["awaiting_confirmation"]
    assert (
        client.post(
            path, headers=headers, json={"turn": 3, "text": "I have chest pain"}
        ).json()["outcome"]
        == "Emergency advice"
    )
