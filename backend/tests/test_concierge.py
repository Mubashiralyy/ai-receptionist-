"""Fictional follow-up questions and clinician availability on medicare_test only."""

from sqlalchemy import text

from backend.app import calls
from backend.app.concierge import parse_plan, public_question
from backend.app.database import Session, engine, one
from backend.app.dialogue import respond


def test_offline_followups(client):
    assert engine.url.database == "medicare_test"
    state = client.post("/api/calls/browser/start").json()

    def say(phrase):
        result = client.post(
            "/api/calls/browser/" + state["id"],
            json={"turn": state["turn"], "text": phrase, "hands_free": True},
        )
        assert result.is_success
        state.update(result.json())
        return state["reply"]

    with Session() as db:
        size = one(db, "select count(*) as n from doctors where active")["n"]
    assert "yoga" in say("Do you offer yoga classes?").lower()
    for question in (
        "how many doctor you have",
        "total doctors in your team",
        "I was asking how many doctors you guys have",
    ):
        response = say(question)
        assert str(size) in response and (
            "active doctors" in response or "in total" in response
        )
    assert "Orthopaedics" in say("My bone is fractured and I want to visit")
    assert "only listed doctor" in say("Is this the only doctor here?")
    assert "just one doctor" in say("I said is that the only doctor available?")
    assert "one doctor in Orthopaedics" in say(
        "I dont' want to visit this doctor, is there any other doctor?"
    )
    note = say("I don't know the name. Can you suggest someone?")
    assert "staff" in note and "date" not in note.lower()
    assert say("Sorry?") == note
    assert "Orthopaedics" in say("Is their any other doctor available?")
    say("end call")
    with Session() as db:
        assert not one(
            db, "select id from appointments where call_id=:cid", cid=state["id"]
        )


def test_live_roster_filters_declined_doctors_and_inactive_records(accounts):
    call = {"state": {}}
    with Session() as db:
        say = lambda t: respond(db, call, t)
        assert "Dermatology" in say("I want to book a visit for a rash on Monday")
        original = call["state"]["doctor"]
        name = call["state"]["doctor_name"]
        second = say("Could I see somebody else?")
        assert "Dr " in second and name not in second
        assert "openings" in say("yes please")
        assert call["state"]["doctor"] != original
        assert "2 active doctors" in say("How many dermatologists are on your team?")
        db.execute(
            text("update doctors set active=false where id=:id"), {"id": original}
        )
        assert "1 active doctor" in say("How many doctors in dermatology?")
        assert "one doctor" in say("Any other specialist?")
        db.rollback()


def test_privacy_and_read_only_plans(accounts):
    for utterance in (
        "My phone is 03331234567",
        "My name is Jamie Example",
        "Yes",
        "Help me with my chest pain",
        "How old am I? I am 42",
    ):
        assert not public_question(utterance, {}, None)
    query = public_question("How many doctors work here?", {}, None)
    assert query
    assert not parse_plan("confirm|yes", query)
    assert not parse_plan("chat|Your appointment has been booked.", query)
    assert parse_plan("count|We have 99 doctors.", query) == ("count", "")
    assert not public_question("Can you talk?", {"step": "confirm"}, None)
    assert parse_plan("count|We have {count} doctors {scope}.", query)[1]


def test_browser_llm_understanding_and_verified_values(client, monkeypatch):
    from backend.app.database import settings

    requests = []

    def plan(public):
        requests.append(public)
        return (
            ("count", "There are {count} doctors {scope}.")
            if len(requests) == 1
            else ("chat", "I'd go with tea. How about you?")
        )

    monkeypatch.setattr(settings, "groq_replies", True)
    monkeypatch.setattr(calls, "interpret", plan)
    data = client.post("/api/calls/browser/start").json()

    def say(utterance):
        data.update(
            client.post(
                "/api/calls/browser/" + data["id"],
                json={"text": utterance, "hands_free": True, "turn": data["turn"]},
            ).json()
        )
        return data["reply"]

    with Session() as db:
        n = one(db, "select count(*) n from doctors where active")["n"]
    assert f"There are {n} doctors" in say("How big is the team?")
    assert "tea" in say("Do you like coffee or tea?")
    assert len(requests) == 2
    say("End call")


def test_alternative_after_name_preserves_draft(client):
    state = client.post("/api/calls/browser/start").json()

    def say(phrase):
        reply = client.post(
            "/api/calls/browser/" + state["id"],
            json={"turn": state["turn"], "text": phrase, "hands_free": True},
        )
        assert reply.is_success
        state.update(reply.json())
        return state["reply"]

    assert "openings" in say("I want an appointment for a skin rash on Monday")
    say("first")
    say("Jamie Sample")
    say("0345")
    assert "check their openings" in say("I don't want to see this doctor")
    assert "openings" in say("yes")
    assert "remaining digits" in say("second")
    assert "old" in say("4448899")
    check = say("31")
    assert "Jamie Sample" in check and "4 4 4, 8 8 9 9" in check
    say("end call")
    with Session() as db:
        assert not one(
            db, "select id from appointments where call_id=:id", id=state["id"]
        )
