"""Conversation-quality tests with a stubbed clinic database.

These exercise the real dialogue pipeline (routing, interruptions, resume,
fees in recap) without PostgreSQL: doctor/FAQ/booking lookups are faked,
the intent classifier is the locally trained model when present.
"""

import os
from contextlib import nullcontext
from datetime import datetime, time, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1/clinic")
os.environ.setdefault("JWT_SECRET", "test-secret-value-that-is-long-enough-123456")
os.environ.setdefault("VOICE_SECRET", "test-secret-value-that-is-long-enough-123456")

import pytest

from backend.app import clinic_questions, dialogue, directory, intent, matching

DOCTORS = [
    {"id": 1, "name": "Noor Ali", "specialty": "General Medicine", "fee": 2000,
     "qualifications": "MBBS", "experience": 10},
    {"id": 2, "name": "Sara Khan", "specialty": "Dermatology", "fee": 3000,
     "qualifications": "MBBS FCPS", "experience": 8},
    {"id": 3, "name": "Bilal Ahmed", "specialty": "Paediatrics", "fee": 2500,
     "qualifications": "MBBS DCH", "experience": 12},
    {"id": 4, "name": "Hina Tariq", "specialty": "Dentistry", "fee": 3500,
     "qualifications": "BDS", "experience": 6},
]
FAQS = [
    {"question": "What are your opening hours?",
     "answer": "We are open Monday to Saturday, 9 AM to 9 PM."},
    {"question": "Where is the clinic located?",
     "answer": "We are on Main Boulevard, near City Park."},
    {"question": "Is parking available?",
     "answer": "Yes, free parking is available outside the clinic."},
    {"question": "Can I walk in without an appointment?",
     "answer": "Walk-ins are welcome, but booked patients are seen first."},
    {"question": "Do you open on Sunday?",
     "answer": "We are closed on Sundays."},
]
SERVICES = [
    {"name": "Complete blood count", "fee": 800, "description": "Blood test"},
    {"name": "Ultrasound", "fee": 4000, "description": "Imaging"},
]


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
    q = query.lower()
    if "from faqs" in q:
        for faq in FAQS:
            if faq["question"].lower() == str(kw.get("question", "")).lower():
                return {"answer": faq["answer"]}
        return None
    return None


def _find_doctors(db, text):
    text = text.lower()
    for key, doc in (("skin", DOCTORS[1]), ("rash", DOCTORS[1]),
                     ("dental", DOCTORS[3]), ("teeth", DOCTORS[3]),
                     ("child", DOCTORS[2]), ("bach", DOCTORS[2]),
                     ("beti", DOCTORS[2]), ("beta", DOCTORS[2])):
        if key in text:
            return [doc]
    if "general" in text or "checkup" in text:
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
    monkeypatch.setattr(dialogue, "answer",
                        lambda text, faqs: next(
                            (f["answer"] for f in faqs
                             if set(f["question"].lower().split()) & set(text.lower().split())
                             and len(set(f["question"].lower().split()) & set(text.lower().split())) >= 3),
                            None))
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


def book_to(say, stop):
    """Drive a booking to the named step; return last reply."""
    replies = [say("I want to book an appointment")]
    if stop == "concern":
        return replies[-1]
    replies.append(say("I have a skin rash"))
    if stop == "date":
        return replies[-1]
    replies.append(say("tomorrow"))
    if stop == "slot":
        return replies[-1]
    replies.append(say("the first one"))
    if stop == "name":
        return replies[-1]
    replies.append(say("Mariyam Fatima"))
    if stop == "phone":
        return replies[-1]
    replies.append(say("zero three four five one two three four five six seven"))
    if stop == "age":
        return replies[-1]
    replies.append(say("twenty"))
    return replies[-1]  # confirm



# --- Booking, fees, completion -------------------------------------------------

def test_booking_recap_and_completion_include_fee():
    call, say = make_call()
    recap = book_to(say, "confirm")
    assert "Dr Sara Khan" in recap
    assert "consultation fee is 3,000 rupees" in recap
    done = say("yes")
    assert "Booked" in done and "reference is 123456789" in done
    assert "fee with Dr Sara Khan is 3,000 rupees" in done


def test_family_multiple_booking():
    call, say = make_call()
    reply = say("mere do bachon ki appointment kar dein")
    assert "one at a time" in reply or "first" in reply.lower()


def test_cancel_and_reschedule_start():
    for text in ("cancel my appointment", "meri appointment cancel kar dein"):
        call, say = make_call()
        assert "reference" in say(text).lower()
    call, say = make_call()
    assert "reference" in say("move my appointment to next week").lower()


# --- Mid-booking interruptions: answer, then resume exactly -------------------

@pytest.mark.parametrize("stop,question,answer_hint,resume_hint", [
    ("concern", "parking hai kya wahan", "parking", "reason"),
    ("date", "doctor ki fees kitni hai", "3,000", "day and time"),
    ("slot", "clinic timings kya hain", "9 AM", "Which time works"),
    ("name", "where is the clinic located", "Main Boulevard", "patient's name"),
    ("phone", "walk in kar sakte hain kya", "Walk-ins", "mobile number"),
    ("age", "how much is the fee", "3,000", "How old"),
    ("confirm", "parking available hai", "parking", "Please confirm"),
])
def test_interruption_resumes_same_step(stop, question, answer_hint, resume_hint):
    call, say = make_call()
    book_to(say, stop)
    before = {k: call["state"].get(k) for k in
              ("name", "phone", "age", "starts", "doctor_name")}
    reply = say(question)
    assert answer_hint in reply
    assert resume_hint in reply
    after = {k: call["state"].get(k) for k in before}
    assert after == before  # nothing collected was lost or re-asked


def test_two_interruptions_in_a_row():
    call, say = make_call()
    book_to(say, "phone")
    assert "parking" in say("is parking available").lower()
    reply = say("clinic kab khulta hai")
    assert "9 AM" in reply and "mobile number" in reply
    assert call["state"]["name"] == "Mariyam Fatima"
    assert "How old" in say(
        "zero three four five one two three four five six seven")


def test_roman_urdu_interruption_at_confirm_keeps_details():
    call, say = make_call()
    book_to(say, "confirm")
    reply = say("fees kitni hai doctor ki")
    assert "3,000" in reply and "Please confirm" in reply
    assert "Mariyam Fatima" in reply
    assert "Booked" in say("yes")


# --- Information questions ------------------------------------------------------

@pytest.mark.parametrize("question,hint", [
    ("what are the clinic timings", "9 AM"),
    ("clinic kahan hai address bata dein", "Main Boulevard"),
    ("is parking available", "parking"),
    ("can I walk in without an appointment", "Walk-ins"),
    ("what departments do you have", "Dermatology"),
    ("who are the doctors here", "Sara Khan"),
    ("do you do blood tests", "blood"),
])
def test_information_questions(question, hint):
    call, say = make_call()
    assert hint.lower() in say(question).lower()


# --- Safety, medical advice, nonsense, vague -----------------------------------

def test_emergency_rules_first():
    call, say = make_call()
    reply = say("my father has severe chest pain")
    assert "emergency" in reply.lower()
    assert call.get("outcome") == "Emergency advice"


def test_medical_advice_refused_safely():
    call, say = make_call()
    reply = say("which medicine should I take for fever")
    assert "qualified clinician" in reply or "administration" in reply


def test_nonsense_redirected_not_stuck():
    call, say = make_call()
    reply = say("tell me a joke about cricket")
    assert reply and "clinic" in reply.lower() or "help" in reply.lower()


def test_vague_requests_get_concrete_choices_not_loop():
    call, say = make_call()
    first = say("hmm woh cheez")
    second = say("pata nahi kuch")
    assert first != second or "staff" in second.lower() or "book" in second.lower()


def test_greeting_and_aside_mid_booking():
    call, say = make_call()
    assert "help" in say("Assalam o alaikum").lower()
    book_to(say, "name")
    reply = say("how are you")
    assert "well" in reply.lower()
    assert call["state"]["step"] == "name"


# --- Landing-page appointment lookup -------------------------------------------

def test_lookup_requires_reference_and_mobile(monkeypatch):
    from backend.app import clinic

    row = {"reference": 123456789, "starts": "2026-12-29T10:00:00+05:00",
           "status": "Booked", "doctor": "Sara Khan", "fee": 3000,
           "specialty": "Dermatology", "patient": "Mariyam Fatima"}
    monkeypatch.setattr(clinic, "one",
                        lambda db, q, **kw: row if kw.get("ref") == 123456789
                        and kw.get("phone") == "+923451234567" else None)
    monkeypatch.setattr(clinic, "check_rate", lambda key, limit: None)

    class Req:
        client = type("C", (), {"host": "127.0.0.1"})()

    ok = clinic.lookup(clinic.Lookup(reference="123456789", mobile="0345 1234567"),
                       Req(), db=None)
    assert ok["found"] and ok["appointment"]["fee"] == 3000
    wrong_mobile = clinic.lookup(
        clinic.Lookup(reference="123456789", mobile="0300 9999999"), Req(), db=None)
    wrong_ref = clinic.lookup(
        clinic.Lookup(reference="987654321", mobile="0345 1234567"), Req(), db=None)
    assert not wrong_mobile["found"] and not wrong_ref["found"]
    # Same message either way: never reveals which part was wrong.
    assert wrong_mobile["message"] == wrong_ref["message"]
