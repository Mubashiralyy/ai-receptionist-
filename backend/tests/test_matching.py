"""Fictional call sequences and isolated scheduling data for medicare_test."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app.database import Session, now, one, settings
from backend.app.dialogue import respond
from backend.app.main import app


def test_department_and_real_slot(accounts):
    day = now().date() + timedelta(days=40)
    day += timedelta(days=(-day.weekday()) % 7)
    call = {"state": {}}
    with Session() as db:
        db.execute(
            text(
                "update doctors set leave_days=jsonb_build_array(cast(:day as text)) where name='Sana Tariq'"
            ),
            {"day": day.isoformat()},
        )
        assert "reason" in respond(db, call, "I want to book an appointment")
        reply = respond(db, call, "I have a rash")
        assert "Dermatology" in reply and "day" in reply
        reply = respond(db, call, day.isoformat() + " afternoon")
        assert "Dr Saad Mir" in reply and "PM" in reply and "AM" not in reply
        assert "patient's name" in respond(db, call, "first")
        assert call["state"]["doctor_name"] == "Saad Mir"


@pytest.mark.parametrize(
    "reason,department",
    [
        ("toothache", "Dentistry"),
        ("my knee hurts", "Orthopaedics"),
        ("my child has a fever", "Paediatrics"),
        ("acne", "Dermatology"),
        ("I don't know", "General Medicine"),
    ],
)
def test_sip_concern_remembers_time(client, reason, department):
    headers = {"x-voice-key": settings.voice_secret}
    data = client.post("/api/calls", headers=headers).json()
    path = "/api/calls/" + data["id"]
    for line in ["Book an appointment next Monday afternoon", reason]:
        data = client.post(
            path, headers=headers, json={"turn": data["turn"], "text": line}
        ).json()
    assert department in data["reply"] and "PM" in data["reply"]
    assert "prefer" not in data["reply"].split("openings")[0]


def test_guest_browser_cookie_and_booking(client):
    with TestClient(app, headers={"x-clinic": "1"}) as guest:
        initial = guest.post("/api/calls/browser/start")
        assert "HttpOnly" in initial.headers["set-cookie"]
        data = initial.json()
        path = "/api/calls/browser/" + data["id"]
        assert client.post(path, json={"turn": 1, "text": "hello"}).status_code == 404
        assert guest.get("/api/calls").status_code == 401
        assert guest.post("/api/calls").status_code == 401

        def say(line):
            result = guest.post(path, json={"text": line, "turn": data["turn"]})
            assert result.is_success
            data.update(result.json())
            return data["reply"]

        assert "reason" in say("I want to book an appointment")
        assert "Dentistry" in say("tooth pain, Monday morning")
        assert "patient's name" in say("first")
        say("Amin Example")
        say("03001237478")
        assert "Please confirm" in say("27")
        with Session() as db:
            assert not one(
                db, "select id from appointments where call_id=:id", id=data["id"]
            )
        assert "Booked" in say("yes") and not data["done"]
        say("end call")
        assert data["done"]
        with Session() as db:
            assert (
                one(
                    db,
                    "select source from appointments where call_id=:id",
                    id=data["id"],
                )["source"]
                == "AI browser"
            )
        assert (
            guest.post(path, json={"text": "yes", "turn": data["turn"]}).status_code
            == 404
        )


def test_concern_guards(accounts):
    with Session() as db:
        call = {"state": {}}
        respond(db, call, "I want to book an appointment")
        assert "qualified" in respond(db, call, "Can you diagnose my rash?")
        respond(db, call, "I want to book an appointment")
        assert "emergency" in respond(db, call, "I suddenly lost my vision")
        assert call["outcome"] == "Emergency advice"


def test_symptom_first_and_fallback(accounts):
    with Session() as db:
        call = {"state": {}}
        assert "check appointment" in respond(db, call, "My knee hurts")
        assert "Orthopaedics" in respond(db, call, "yes")
        call = {"state": {}}
        respond(db, call, "I want to book an appointment")
        assert "General Medicine" in respond(db, call, "Something unusual")
        assert "openings" in respond(db, call, "next available")
