"""Synthetic calls on medicare_test. Never contact the provider in this suite."""

from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from backend.app import conversation, intent
from backend.app.database import Session, now, one, settings
from backend.app.dialogue import respond


@pytest.fixture
def voice(client):
    # Same endpoints used by the SIP adapter and the staff voice console.
    current = client.post("/api/calls").json()
    path = "/api/calls/" + current["id"]

    def say(utterance):
        response = client.post(path, json={"text": utterance, "turn": current["turn"]})
        assert response.status_code == 200
        current.update(response.json())
        return current.copy()

    return say


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(settings, "groq_replies", True)
    monkeypatch.setattr(settings, "groq_api_key", "test-only")
    monkeypatch.setattr(conversation, "_cooldown_until", 0)
    sent = []
    replies = []

    def fake(url, *, json, **kwargs):
        sent.append(json)
        assert "tools" not in json
        line = replies.pop(0)
        if isinstance(line, Exception):
            raise line
        if isinstance(line, int):
            return httpx.Response(line, request=httpx.Request("POST", url))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"finish_reason": "stop", "message": {"content": line}}]},
        )

    monkeypatch.setattr(conversation.httpx, "post", fake)
    return sent, replies


def test_social_context_and_history(voice, provider, client):
    sent, replies = provider
    replies.extend(
        [
            "I'm doing well, thank you! How can I help?",
            "What is the main reason for your visit?",
        ]
    )
    social = voice("How are you today?")
    assert social["intent"] == "wellbeing" and social["source"] == "Groq"
    assert "doing well" in social["reply"]
    booking = voice("I want to book an appointment")
    assert booking["prediction"]["intent"] == booking["intent"] == "book_appointment"
    assert booking["source"] == "Groq" and "reason" in booking["reply"]
    assert 0 < booking["prediction"]["confidence"] <= 1
    assert len(sent) == 2
    history = next(
        x for x in client.get("/api/calls").json() if x["id"] == booking["id"]
    )
    assert history["transcript"][-2]["prediction"] == booking["prediction"]
    assert history["transcript"][-1]["source"] == "Groq"


def test_ml_directs_the_operation(monkeypatch):
    # A keyword-free utterance routed differently solely by local inference.
    for classification, action in [
        ("cancel_appointment", "cancel"),
        ("reschedule_appointment", "reschedule"),
    ]:
        monkeypatch.setattr(
            intent,
            "predict",
            lambda _, label=classification: {
                "intent": label,
                "model": "test",
                "low": False,
                "confidence": 0.99,
            },
        )
        call = {"state": {}}
        with Session() as db:
            assert "reference" in respond(db, call, "Please help with my visit")
        assert call["state"]["action"] == action


@pytest.mark.parametrize(
    "text",
    [
        "Do not cancel my appointment",
        "I want to book and cancel an appointment",
        "cancel and rebook",
    ],
)
def test_conflicting_requests_do_not_start_changes(voice, text):
    response = voice(text)
    assert response["intent"] == "clarify_action"
    with Session() as db:
        assert not one(db, "select state from calls where id=:id", id=response["id"])[
            "state"
        ].get("action")


def test_low_confidence_cannot_start_action(voice, monkeypatch):
    monkeypatch.setattr(
        intent,
        "predict",
        lambda text: {
            "intent": "cancel_appointment",
            "confidence": 0.2,
            "model": "test",
            "low": True,
        },
    )
    response = voice("cancel my appointment")
    assert response["intent"] == "clarify_action"
    assert response["prediction"]["low"]


def test_fee_interruption_and_provider_timeout_during_booking(voice, provider):
    sent, replies = provider
    replies.extend(["Which time suits you best?", httpx.ReadTimeout("test timeout")])
    day = now().date() + timedelta(weeks=10)
    day -= timedelta(days=day.weekday())
    offer = voice(f"Book an appointment with Dr Malik on {day.isoformat()}")
    assert "openings" in offer["reply"] and offer["source"] == "Groq"
    fee = voice("How much does it cost?")
    assert (
        "1800" in fee["reply"] and "time" in fee["reply"] and fee["source"] == "Local"
    )
    assert "full name" in voice("first")["reply"]
    voice("Rana Example")
    assert "I heard" in voice("03001238456")["reply"]
    voice("yes")
    recap = voice("5 January 1999")
    assert "Please confirm" in recap["reply"]
    with Session() as db:
        assert not one(
            db, "select id from appointments where call_id=:id", id=offer["id"]
        )
    assert "confirm" in voice("maybe")["reply"]
    done = voice("yes")
    assert done["done"] and done["outcome"] == "Booked" and done["source"] == "Local"
    with Session() as db:
        assert (
            one(
                db,
                "select count(*) n from appointments where call_id=:id",
                id=offer["id"],
            )["n"]
            == 1
        )
    assert len(sent) == 2 and "Malik" not in str(sent) and "1800" not in str(sent)


def test_cancel_requires_identity_and_confirmation(voice, provider):
    sent, _ = provider
    day = now() + timedelta(weeks=14)
    start = (day - timedelta(days=day.weekday())).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    with Session.begin() as db:
        patient = one(
            db, "select id,phone,dob from patients where active order by id limit 1"
        )
        ref = one(
            db,
            """insert into appointments(doctor_id,patient_id,starts,ends,source,request_id,status)
            values (1,:p,:s,:e,'Administrator',:r,'Booked') returning id""",
            p=patient["id"],
            s=start,
            e=start + timedelta(minutes=30),
            r=uuid4(),
        )["id"]
    assert "reference" in voice("Please cancel my appointment")["reply"]
    voice(str(ref))
    voice(patient["phone"])
    voice("yes")
    assert "confirm" in voice(str(patient["dob"]))["reply"]
    assert voice("no")["done"] is False
    with Session() as db:
        assert (
            one(db, "select status from appointments where id=:i", i=ref)["status"]
            == "Booked"
        )
    voice("Cancel my appointment")
    voice(str(ref))
    voice(patient["phone"])
    voice("yes")
    voice(str(patient["dob"]))
    assert voice("yes")["outcome"] == "Cancelled"
    assert not sent


@pytest.mark.parametrize(
    "line",
    [
        "I booked you for Monday. What else can I do?",
        "The fee is 500 rupees. What else?",
        "Tell me your password?",
        "bad",
        429,
    ],
)
def test_unsafe_or_missing_wording_keeps_verified_answer(voice, provider, line):
    sent, replies = provider
    replies.append(line)
    result = voice("How much does Dr Raza charge?")
    assert result["source"] == "Local" and "3200" in result["reply"]
    assert "Raza" not in str(sent)
    assert not result["done"]


def test_emergency_and_medical_questions_stay_local(voice, provider):
    sent, _ = provider
    assert "qualified" in voice("Should I take antibiotics?")["reply"]
    assert voice("I have chest pain, please book me")["outcome"] == "Emergency advice"
    assert not sent


def test_public_browser_small_talk_is_read_only(client, provider):
    sent, replies = provider
    replies.append("I'm doing well! How can I help you?")
    assert (
        "doing well"
        in client.post("/api/clinic/ask", json={"text": "How are you?"}).json()["reply"]
    )
    assert (
        "personal requests"
        in client.post("/api/clinic/ask", json={"text": "Book me"}).json()["reply"]
    )
    assert len(sent) == 1


def test_reschedule_remembers_day_when_verifying(voice):
    start = now() + timedelta(weeks=18)
    start = (start - timedelta(days=start.weekday())).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    new_day = (start + timedelta(weeks=1)).date()
    with Session.begin() as db:
        patient = one(
            db, "select id,phone,dob from patients where active order by id limit 1"
        )
        ref = one(
            db,
            """insert into appointments(doctor_id,patient_id,starts,ends,source,request_id,status)
            values (1,:p,:s,:e,'Administrator',:r,'Booked') returning id""",
            p=patient["id"],
            s=start,
            e=start + timedelta(minutes=30),
            r=uuid4(),
        )["id"]
    assert (
        "reference"
        in voice(f"Move my appointment to {new_day.isoformat()} afternoon")["reply"]
    )
    voice(str(ref))
    voice(patient["phone"])
    slots = voice(str(patient["dob"]))["reply"]
    assert "openings" in slots and "PM" in slots and "AM" not in slots
    assert "confirm" in voice("first")["reply"]
    assert voice("yes")["outcome"] == "Rescheduled"
    with Session() as db:
        actual = one(db, "select starts from appointments where id=:i", i=ref)["starts"]
        assert actual.date() == new_day and actual.hour >= 12


def test_sip_and_staff_share_the_same_decision_path(client, provider):
    sent, replies = provider
    replies.append("What is your main concern?")
    headers = {"x-voice-key": settings.voice_secret}
    initial = client.post("/api/calls", headers=headers).json()
    path = "/api/calls/" + initial["id"]
    result = client.post(
        path, headers=headers, json={"text": "I want to book an appointment", "turn": 1}
    ).json()
    assert result["intent"] == "book_appointment" and result["source"] == "Groq"
    assert client.post(path, json={"text": "end call", "turn": 3}).status_code == 404
    assert client.post(
        path, headers=headers, json={"text": "end call", "turn": 3}
    ).json()["done"]
    assert len(sent) == 1


def test_concurrent_change_cannot_be_overwritten(client, monkeypatch):
    current = client.post("/api/calls").json()

    def interrupt(goal, topic, previous):
        with Session.begin() as db:
            db.execute(text("set local lock_timeout='1s'"))
            one(
                db,
                "update calls set outcome='Ended' where id=:id returning id",
                id=current["id"],
            )
        return "How can I help?"

    monkeypatch.setattr(conversation, "generate", interrupt)
    response = client.post(
        "/api/calls/" + current["id"], json={"text": "hello", "turn": 1}
    )
    assert response.status_code == 409
