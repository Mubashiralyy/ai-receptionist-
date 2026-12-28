"""Fictional phone and browser conversations, using only the test database."""

from copy import deepcopy

import pytest

from backend.app.database import Session, settings
from backend.app.dialogue import respond
from backend.app.intent import social_topic


def phone(client):
    headers = {"x-voice-key": settings.voice_secret, "x-phone-provider": "deepgram"}
    current = client.post("/api/calls", headers=headers).json()
    path = "/api/calls/" + current["id"]

    def say(text, spoken=None):
        response = client.post(
            path,
            headers=headers,
            json={"text": text, "turn": current["turn"], "previous_wording": spoken},
        )
        assert response.is_success
        result = response.json()
        current.update(result)
        return result

    return say


def test_conversational_phone_and_tracking(client):
    say = phone(client)
    initial = say("Hello, how are you?")
    assert initial["dialogue"]["topic"] == "wellbeing"
    assert "doing well" in initial["reply"]
    wording = "I'm feeling great, thanks! How may I help?"
    sound = say("Can you hear me?", wording)
    assert sound["dialogue"]["topic"] == "connection"
    assert "hear you" in sound["reply"]
    assert say("I want to book an appointment")["dialogue"]["topic"] == "concern"
    date = say("I have a rash")
    assert "Dermatology" in date["reply"] and "dialogue" not in date
    audio = say("Hello?", "I made up a doctor")
    assert audio["dialogue"] == {"topic": "connection", "resume": "date"}
    assert "hear you" in audio["reply"] and "day" in audio["reply"]
    again = say("Hello?")
    assert again["dialogue"]["resume"] == "check_audio"
    assert again["reply"] != audio["reply"] and "Can you hear me" in again["reply"]
    assert "day and time" in say("Yes, I can hear you now.")["reply"]
    slots = say("Next Monday afternoon")
    assert "openings" in slots["reply"] and "Dermatology" in slots["reply"]
    assert "dialogue" not in slots
    assert say("Please repeat that")["reply"] == slots["reply"]
    assert say("Hey, are you still there?")["dialogue"]["resume"] == "slot"
    assert "patient's name" in say("first")["reply"]
    handoff = say("Can you hear me now?")
    assert "patient's name" in handoff["reply"] and "dialogue" not in handoff
    assert say("I have chest pain")["outcome"] == "Emergency advice"
    call = next(
        item for item in client.get("/api/calls").json() if item["id"] == initial["id"]
    )
    assert call["transcript"][2]["text"] == wording
    assert call["transcript"][2]["source"] == "Deepgram"
    assert all("made up" not in msg["text"] for msg in call["transcript"])


@pytest.mark.parametrize(
    "step",
    ["name", "phone", "ref", "confirm", "message", "dob", "date", "slot", "concern"],
)
def test_asides_cannot_advance_any_workflow(step):
    call = {"state": {"step": step, "action": "book"}}
    original = deepcopy(call["state"])
    with Session() as db:
        for line in [
            "Can you hear me?",
            "How are you?",
            "One moment please",
            "Can you repeat that?",
            "I can't hear you",
            "Hi there!",
            "Thank you",
        ]:
            assert respond(db, call, line)
            assert call["state"] == original
            assert "outcome" not in call and "message" not in call


def test_guest_connection_check_preserves_booking(client):
    path = "/api/calls/browser/"
    data = client.post(path + "start").json()

    def say(text):
        res = client.post(
            path + data["id"],
            json={"text": text, "turn": data["turn"], "previous_wording": "fake text"},
        )
        assert res.is_success
        data.update(res.json())
        return data["reply"]

    assert "hear you" in say("Hello, can you hear me?")
    assert "reason" in say("I want to book an appointment")
    assert "reason" in say("Hello?")
    assert "Dentistry" in say("I have a toothache")
    assert "day" in say("Are you there?")
    assert "openings" in say("Monday morning")
    assert "fake text" not in say("Say that again")
    assert "patient's name" in say("First")


def test_greeting_does_not_replace_request():
    assert social_topic("Hello! I want to cancel my appointment.") is None
    assert social_topic("Hello, tomorrow morning") is None
    assert social_topic("Hi there, how are you today?") == "wellbeing"
    assert social_topic("Hello, can you hear me now?") == "connection"
    assert social_topic("thank you bye") is None
