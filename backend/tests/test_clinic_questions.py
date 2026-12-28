"""Synthetic clinic inquiries during a booking. No external speech requests."""

from copy import deepcopy

import pytest
from sqlalchemy import text

from backend.app.clinic_questions import ADDRESS, clinic_topic
from backend.app.database import Session, one, settings
from backend.app.dialogue import respond


@pytest.mark.parametrize("phone", [False, True])
def test_switch_from_dates_to_information_and_back(client, phone):
    path = "/api/calls"
    headers = (
        {"x-voice-key": settings.voice_secret, "x-phone-provider": "deepgram"}
        if phone
        else {}
    )
    data = client.post(
        path if phone else path + "/browser/start", headers=headers
    ).json()
    path += ("/" if phone else "/browser/") + data["id"]

    def ask(line):
        res = client.post(
            path, headers=headers, json={"text": line, "turn": data["turn"]}
        )
        assert res.is_success
        response = res.json()
        data.update(response)
        assert not response["done"]
        return response["reply"]

    assert "reason" in ask("I want to book an appointment")
    assert "Dentistry" in ask("A toothache")
    assert "earliest" in ask("I don't know yet")
    assert "walk-ins" in ask("I just want to visit").lower()
    assert "listening" in ask("Like...")
    assert "know" in ask("Can I know something about...")
    overview = ask("Can I know something about your clinic?")
    assert "MediCare" in overview and "departments" in overview
    assert "services include" in ask("Tell me more about your clinic")
    for location in ("Where is it?", "Where exactly", "Where are you located"):
        answer = ask(location)
        assert "Crescent Lane" in answer and "day and time" not in answer
    assert "9 am" in ask("When do you open?")
    assert "Dentistry" in ask("How about next Monday afternoon?")
    assert "patient's name" in ask("First?")
    assert "Crescent Lane" in ask("Where is your clinic?")
    with Session() as db:
        state = one(db, "select state from calls where id=:id", id=data["id"])["state"]
        assert state["step"] == "name" and "name" not in state
        assert not one(
            db, "select id from appointments where call_id=:id", id=data["id"]
        )


def test_location_uses_current_faq_and_preserves_confirm(accounts):
    with Session() as db:
        db.execute(
            text(
                "update faqs set answer='New address in test city.' where question=:q"
            ),
            {"q": ADDRESS},
        )
        call = {"state": {"step": "confirm", "action": "book"}}
        state = deepcopy(call["state"])
        assert respond(db, call, "Where is it?") == "New address in test city."
        assert call["state"] == state
        assert (
            "emergency"
            in respond(db, call, "Where is the clinic? I have chest pain.").lower()
        )


def test_unsure_caller_can_accept_earliest_without_booking(client):
    data = client.post("/api/calls").json()
    for line in ("I want to book an appointment", "toothache", "I'm not sure", "yes"):
        data = client.post(
            "/api/calls/" + data["id"], json={"turn": data["turn"], "text": line}
        ).json()
    assert "openings" in data["reply"] and not data["done"]


def test_unknown_date_does_not_loop(client):
    data = client.post("/api/calls").json()
    replies = []
    for line in (
        "I want to book an appointment",
        "toothache",
        "something else",
        "something else",
    ):
        data = client.post(
            "/api/calls/" + data["id"], json={"turn": data["turn"], "text": line}
        ).json()
        replies.append(data["reply"])
    assert replies[-2] != replies[-1] and "pause" in replies[-1]


def test_location_does_not_match_unrelated_topics():
    assert clinic_topic("What's your email address?") is None
    assert clinic_topic("Where can I park my car?") == "parking"
    assert clinic_topic("Where is my test report?") is None
    assert clinic_topic("Tell me about your clinic") == "clinic_overview"
    assert clinic_topic("Where's the clinic?") == "location_information"
