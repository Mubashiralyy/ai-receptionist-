"""Fictional caller events and aggregate reports. Only run against medicare_test."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app import calls
from backend.app.database import Session, engine
from backend.app.language import patient_name
from backend.app.main import app
from ml.demand import features


def start(client):
    assert engine.url.database == "medicare_test"
    return client.post("/api/calls/browser/start").json()


def send(client, current, message, lang="en-PK"):
    r = client.post(
        "/api/calls/browser/" + current["id"],
        json={
            "turn": current["turn"],
            "text": message,
            "hands_free": True,
            "language": lang,
        },
    )
    assert r.status_code == 200
    current.update(r.json())
    if not current["done"]:
        assert "Max-Age=3600" in r.headers["set-cookie"]
    return current["reply"]


def test_browser_after_fifty_turns(client, monkeypatch):
    def never(*args):
        raise AssertionError("Unexpected remote wording")

    monkeypatch.setattr(calls, "finish", never)
    state = start(client)
    with Session.begin() as db:
        db.execute(
            text("""update calls set updated=now()-interval '20 minutes',
            transcript=transcript || (select jsonb_agg(jsonb_build_object('role',case when i%2=0 then 'AI' else 'Caller' end,'text','hello')) from generate_series(1,120) i)
            where id=:id"""),
            {"id": state["id"]},
        )
    state["turn"] = 121
    assert "reason" in send(client, state, "I want to book an appointment")
    assert "Earth" in send(client, state, "Which planet are you from?")
    assert "Dentistry" in send(client, state, "I have a toothache Monday morning")
    assert "patient's name" in send(client, state, "first")
    assert "mobile" in send(client, state, "My name is Muhammad Abdullah Nasir")
    assert "Saira Khan" in send(client, state, "Actually my name is Saira Khan")
    assert "day" in send(client, state, "another day")
    send(client, state, "end call")
    assert state["done"] and state["turn"] == 137
    with Session() as db:
        log = db.execute(
            text("select transcript from calls where id=:id"), {"id": state["id"]}
        ).scalar_one()
    assert len(log) == state["turn"] and log[1]["text"] == "hello"
    assert log[-1]["processing_ms"] >= 0


def test_bilingual_prompts_and_safety(client):
    state = start(client)
    assert "وجہ" in send(client, state, "مجھے اپائنٹمنٹ چاہیے", "ur-PK")
    assert "دستیاب" in send(client, state, "دانت میں درد ہے پیر صبح", "ur-PK")
    assert "نام" in send(client, state, "پہلا", "ur-PK")
    assert "emergency" in send(client, state, "مجھے سانس لینے میں مشکل ہے", "ur-PK")
    assert state["done"]
    assert (
        patient_name("my name is m-u-h-a-m-m-a-d abdullah nasir")
        == "Muhammad Abdullah Nasir"
    )
    assert patient_name("yes confirm") is None


def test_reports(client):
    for path in (
        "insights",
        "insights/live",
        "lab/experiments",
        "lab/experiments/dataset",
    ):
        with TestClient(app) as guest:
            assert guest.get("/api/" + path).status_code == 401
    state = start(client)
    assert client.get("/api/insights/live").json()["browser"] >= 1
    send(client, state, "where is the clinic")
    send(client, state, "end call")
    result = client.get("/api/insights").json()
    assert result["closed"] > 0 and result["samples"] >= 2
    assert "transcript" not in result
    forecast = client.get("/api/lab/demand").json()
    assert all(0 <= day["alternative"] <= day["capacity"] for day in forecast["days"])
    report = client.get("/api/lab/experiments").json()
    assert sum(report["training_counts"].values()) == report["splits"]["train"] > 10000
    assert report["augmentation"] == 9800
    assert client.get("/api/lab/experiments/dataset").status_code == 200


def test_forecast_never_uses_target_week():
    target = date(2026, 12, 23)
    data = {(target - timedelta(weeks=n), "Dental"): n for n in range(1, 5)}
    original = features(target, "Dental", 16, ["Dental"], data)
    for d in range(7):
        data[target - timedelta(days=d), "Dental"] = 999
    assert original == features(target, "Dental", 16, ["Dental"], data)
    assert original[6:8] == [2.5, -3]


def test_browser_can_interrupt_slots_and_name_questions(client):
    """Fictional patient and new utterances, no live call replay or external inference."""
    state = start(client)

    def say(text):
        return send(client, state, text)

    assert "departments" in say("I just heard about you clinic")
    assert "virtual receptionist" in say("tell me about yourself")
    assert "Dr Noor Ali" in say("Any Dr Ali?")
    assert "check appointment times" in say("I'm having a headache")
    assert "General Medicine" in say("check time")
    assert "openings" in say("Monday")
    assert "Mariam Iqbal" in say("Sorry I didn't hear, can you say again?")
    assert "Mariam Iqbal" in say("What are available times?")
    assert "patient's name" in say("9:30")
    assert "mobile" in say("Alex Example")
    assert "Alex Example" in say("What's my name?")
    assert "old" in say("03450001122")
    assert "Please confirm" in say("28")
    assert "Alex Example" in say("What name did I give you?")
    assert "Please confirm" in say("yes")
    assert "Booked." in say("yes")
    say("Another appointment for my sister")
    assert "Dentistry" in say("She needs a dentist")
    assert "last booking was Alex Example" in say("Do you remember my name?")
    assert "earliest openings" in say("Who are the doctors available right now?")
    assert "closed" in say("You guys available on Sunday?").lower()
    say("Monday")
    reply = say("I didn't ask for Dr Noor, why are you repeating that?")
    assert "Noor" not in reply and "set that aside" in reply
    assert "earlier confirmed bookings" in say("I don't want to book, okay")
    assert "Goodbye" in say("end call")
    with Session() as db:
        assert (
            db.execute(
                text("select count(*) from appointments where call_id=:cid"),
                {"cid": state["id"]},
            ).scalar_one()
            == 1
        )
    second = start(client)
    assert "Alex Example" not in send(client, second, "Do you remember my name?")


def test_browser_handoff_instead_of_loop(client):
    state = start(client)

    def say(text):
        return send(client, state, text)

    say("I want to book an appointment")
    say("I have a toothache")
    assert "openings" in say("Monday")
    assert "Sorry" in say("Are you even listening?")
    assert "transfer you live" in say("Please handle the call to someone else")
    assert "message" in say("okay")
    note = "Please pass on my question about parking arrangements at the clinic tomorrow morning"
    assert "saved" in say(note)
    assert state["done"]
    with Session() as db:
        row = db.execute(
            text("select outcome, message, escalated from calls where id=:cid"),
            {"cid": state["id"]},
        ).one()
        assert tuple(row) == ("Message recorded", note, True)


def test_unrecognized_slot_does_not_trap_the_caller(client):
    state = start(client)

    def say(text):
        return send(client, state, text)

    say("I want to book an appointment")
    say("toothache")
    say("Monday")
    first = say("random words")
    second = say("random words")
    assert "pause" in second and first != second
    assert "message" in say("yes")
    assert "I stopped" in say("no")
    assert "clinic" in say("Where is the clinic?")


def test_draft_survives_small_talk_and_speech_breaks(client, monkeypatch):
    import httpx

    from backend.app import conversation

    sent = []

    def provider(url, *, json, **kwargs):
        sent.append(str(json["messages"]))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": "I'm having a lovely day. How about you?"
                        },
                    }
                ]
            },
        )

    monkeypatch.setattr(conversation.settings, "groq_replies", True)
    monkeypatch.setattr(conversation, "_cooldown_until", 0)
    monkeypatch.setattr(conversation, "_chat_post", provider)
    monkeypatch.setattr(conversation.settings, "groq_api_key", "unused")
    state = start(client)

    def say(text):
        return send(client, state, text)

    say("I need a dental appointment on Monday")
    assert "patient's name" in say("first")
    assert "mobile" in say("My name is Jordan Example")
    assert "lovely day" in say("How is your day going?")
    assert "Crescent Lane" in say("Where is the clinic?")
    assert "clinician" in say("What medicine should I take?")
    resume = say("Okay, let's book my appointment again")
    assert (
        "Jordan Example" in resume and "mobile" in resume and "full name" not in resume
    )
    say("0345")
    assert "lovely day" in say("Can we chat for a minute?")
    assert "4 digits" in say("Let's get back to my appointment")
    assert "old" in say("1112233")
    assert "message" in say("I want to speak to a real person")
    assert "old" in say("Chalo ab meri appointment dobara book kar do")
    assert "Jordan Example" in say("thirty five")
    assert "lovely day" in say("Do you have any hobbies?")
    assert "Please confirm" in say("yes")
    assert "Booked." in say("yes")
    assert len(sent) == 3
    assert all(
        not any(
            p in req.lower()
            for p in (
                "jordan",
                "example",
                "0345",
                "1112233",
                "dentist",
                "medicine should i",
                "can we chat",
                "are you",
                "monday",
            )
        )
        for req in sent
    )
    say("end call")


def test_no_slow_or_invented_social_audio(monkeypatch):
    import time

    import httpx

    from backend.app import conversation

    monkeypatch.setattr(conversation.settings, "groq_replies", True)
    monkeypatch.setattr(conversation, "_cooldown_until", 0)

    def provider(url, *, json, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": "The appointment has been booked."},
                    }
                ]
            },
        )

    monkeypatch.setattr(conversation, "_chat_post", provider)
    monkeypatch.setattr(conversation.settings, "groq_api_key", "unused")
    assert conversation.finish_social("day", None, "Hello") == ("Hello", "Local")

    def slow(*args):
        time.sleep(0.2)
        return "Too late."

    monkeypatch.setattr(conversation, "generate", slow)
    monkeypatch.setattr(conversation, "SOCIAL_TIMEOUT", 0.01)
    assert conversation.finish_social("day", None, "Welcome") == ("Welcome", "Local")
