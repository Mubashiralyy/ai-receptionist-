"""Messy real-conversation round: complaints, insurance/reports/payment,
symptom empathy, day corrections and closing summary. Stubbed DB, same
pattern as test_conversation_quality.py; no PostgreSQL needed.
"""

import os
from contextlib import nullcontext
from datetime import datetime, time, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://x:x@127.0.0.1/x")
os.environ.setdefault("JWT_SECRET", "test-secret-value-that-is-long-enough-123456")
os.environ.setdefault("VOICE_SECRET", "test-secret-value-that-is-long-enough-123456")

import pytest

from backend.app import clinic_questions, dialogue, directory, intent, matching

DOCTORS = [
    {"id": 1, "name": "Noor Ali", "specialty": "General Medicine", "fee": 2000,
     "qualifications": "MBBS", "experience": 10},
    {"id": 2, "name": "Sara Khan", "specialty": "Dermatology", "fee": 3000,
     "qualifications": "MBBS FCPS", "experience": 8},
    {"id": 3, "name": "Omar Farooq", "specialty": "Orthopaedics", "fee": 3500,
     "qualifications": "MBBS MS", "experience": 14},
]
FAQS = [
    {"question": "What are your opening hours?",
     "answer": "We are open Monday to Saturday, 9 AM to 9 PM."},
    {"question": "Is parking available?",
     "answer": "Yes, free parking is available outside the clinic."},
]
SERVICES = [{"name": "Complete blood count", "fee": 800, "description": "Blood test"}]


class FakeDB:
    def begin_nested(self):
        return nullcontext()


def _rows(db, query, **kw):
    q = query.lower()
    if "from faqs" in q:
        return FAQS
    if "from services" in q:
        return SERVICES
    if "from specialties" in q:
        return [{"name": d["specialty"]} for d in DOCTORS]
    if "from doctors" in q:
        if "id" in kw:
            return [d for d in DOCTORS if d["id"] == kw["id"]]
        return DOCTORS
    return []


def _one(db, query, **kw):
    if "from faqs" in query.lower():
        for faq in FAQS:
            if faq["question"].lower() == str(kw.get("question", "")).lower():
                return {"answer": faq["answer"]}
    return None


def _find_doctors(db, text):
    text = text.lower()
    for key, doc in (("skin", DOCTORS[1]), ("rash", DOCTORS[1]),
                     ("knee", DOCTORS[2]), ("ghutn", DOCTORS[2]),
                     ("bone", DOCTORS[2])):
        if key in text:
            return [doc]
    if "general" in text or "checkup" in text or "fever" in text:
        return [DOCTORS[0]]
    return []


def _slots(db, doctor_id, day, patient=None):
    base = datetime.combine(day, time(10, 0))
    return [base, base + timedelta(hours=2), base + timedelta(hours=5)]


@pytest.fixture(autouse=True)
def stubbed(monkeypatch):
    for module in (dialogue, matching, directory, clinic_questions):
        if hasattr(module, "rows"):
            monkeypatch.setattr(module, "rows", _rows)
        if hasattr(module, "one"):
            monkeypatch.setattr(module, "one", _one)
    monkeypatch.setattr(matching, "active_doctors", lambda db: DOCTORS)
    monkeypatch.setattr(matching, "slots", _slots)
    monkeypatch.setattr(dialogue, "find_doctors", _find_doctors)
    monkeypatch.setattr(directory, "active_doctors", lambda db: DOCTORS)
    monkeypatch.setattr(dialogue, "contact", lambda db: "+92 300 1234567")
    monkeypatch.setattr(dialogue, "answer", lambda text, faqs: None)
    monkeypatch.setattr(dialogue, "save_patient", lambda db, s: {"id": 99})
    monkeypatch.setattr(dialogue, "reserve",
                        lambda *a, **kw: {"id": 123, "voice_reference": "123456789"})
    try:
        intent.predict("hello")
    except Exception:
        monkeypatch.setattr(intent, "predict", lambda text: {
            "intent": "other", "confidence": 0.1, "model": "stub", "low": True,
            "alternatives": [], "margin": 0.0})


def make_call():
    call = {"id": 1, "channel": "Browser", "state": {}, "transcript": [],
            "outcome": "In progress"}
    db = FakeDB()

    def say(text):
        reply = dialogue.respond(db, call, text)
        call["transcript"].append({"role": "Caller", "text": text})
        call["transcript"].append(
            {"role": "AI", "text": reply, "intent": call.get("intent")})
        return reply

    return call, say


def test_complaint_gets_apology_and_staff_message_offer():
    call, say = make_call()
    reply = say("I want to complain, I waited for hours and nobody listened")
    assert "sorry" in reply.lower()
    assert "message" in reply.lower()
    reply = say("yes please")
    assert "message" in reply.lower()
    reply = say("the waiting time was too long yesterday")
    assert "saved" in reply.lower()


def test_angry_caller_deescalated_not_menu_loop():
    call, say = make_call()
    reply = say("this service is very bad, I am angry")
    assert "sorry" in reply.lower()
    assert "understand" not in reply.lower()


def test_complaint_mid_booking_resumes():
    call, say = make_call()
    say("I want to book an appointment")
    say("I have a skin rash")
    reply = say("last time the waiting was bohat dair, shikayat hai")
    assert "sorry" in reply.lower()
    assert call["state"].get("step") in ("date", "slot", "concern")


@pytest.mark.parametrize("question,hint", [
    ("do you accept health insurance", "insurance"),
    ("sehat card chalega yahan", "insurance"),
    ("how do I collect my lab report", "report"),
    ("meri report kab milegi", "report"),
    ("can I pay by card at the clinic", "pay"),
    ("what should I bring to my appointment", "bring"),
    ("is the clinic wheelchair accessible", "wheelchair"),
])
def test_everyday_questions_have_a_path(question, hint):
    call, say = make_call()
    reply = say(question)
    assert hint in reply.lower()
    assert "understand" not in reply.lower()


def test_symptom_empathy_and_department_offer():
    call, say = make_call()
    reply = say("my knee hurts since yesterday")
    assert "sorry" in reply.lower()
    assert "Orthopaedics" in reply
    assert "appointment" in reply.lower()


def test_medicine_request_refused_with_next_step():
    call, say = make_call()
    reply = say("which medicine should I take for fever")
    assert "cannot diagnose or suggest medicine" in reply
    assert "appointment" in reply.lower() or "message" in reply.lower()


def test_day_correction_at_confirm_keeps_details():
    call, say = make_call()
    say("I want to book an appointment")
    say("I have a skin rash")
    say("tomorrow")
    say("the first one")
    say("Mariyam Fatima")
    say("zero three four five one two three four five six seven")
    recap = say("twenty")
    assert "Please confirm" in recap
    reply = say("nahi kal nahi parso")
    assert call["state"].get("name") == "Mariyam Fatima"
    assert call["state"].get("step") in ("date", "slot")
    assert "Mariyam" not in reply or "confirm" in reply.lower()


def test_parso_means_day_after_tomorrow():
    from datetime import date

    from backend.app.database import now

    assert dialogue.parse_day("parso") == now().date() + timedelta(days=2)
    assert dialogue.parse_day("nahi kal nahi parso") == (
        now().date() + timedelta(days=2))


def test_closing_summary_has_doctor_day_fee_reference():
    call, say = make_call()
    say("I want to book an appointment")
    say("I have a skin rash")
    say("tomorrow")
    say("the first one")
    say("Mariyam Fatima")
    say("zero three four five one two three four five six seven")
    say("twenty")
    done = say("yes")
    assert "Booked" in done
    assert "Dr Sara Khan" in done
    assert "3,000 rupees" in done
    assert "reference is 123456789" in done
    assert "anything else" in done.lower()
