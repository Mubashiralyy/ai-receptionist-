"""Check-existing-appointment and forgotten-reference flows, stubbed DB.

No mobile dictation is required for check/reschedule/cancel: reference plus
patient name, or name plus age when the reference is forgotten. Booking on
the phone offers the caller-ID number with a short confirmation.
"""

import os
from contextlib import nullcontext
from datetime import datetime, time, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1/clinic")
os.environ.setdefault("JWT_SECRET", "test-secret-value-that-is-long-enough-123456")
os.environ.setdefault("VOICE_SECRET", "test-secret-value-that-is-long-enough-123456")

import pytest

from backend.app import clinic_questions, dialogue, directory, intent, matching
from backend.app.database import now

DOCTORS = [
    {"id": 1, "name": "Noor Ali", "specialty": "General Medicine", "fee": 2000,
     "qualifications": "MBBS", "experience": 10},
    {"id": 2, "name": "Sara Khan", "specialty": "Dermatology", "fee": 3000,
     "qualifications": "MBBS FCPS", "experience": 8},
]
FAQS = [
    {"question": "What are your opening hours?",
     "answer": "We are open Monday to Saturday, 9 AM to 9 PM."},
    {"question": "Is parking available?",
     "answer": "Yes, free parking is available outside the clinic."},
]


def visit(**over):
    start = datetime.combine(now().date() + timedelta(days=1), time(10, 0),
                             tzinfo=now().tzinfo)
    base = {
        "id": 7, "patient_id": 3, "doctor_id": 2, "starts": start,
        "status": "Booked", "voice_reference": 123456789,
        "age_at_booking": 20, "name": "Mariyam Fatima", "dob": None,
        "reported_age": 20, "age_on": now().date(),
        "doctor": "Sara Khan", "doctor_fee": 3000, "specialty": "Dermatology",
    }
    return {**base, **over}


VISITS = [visit()]


class FakeDB:
    def begin_nested(self):
        return nullcontext()


def _rows(db, query, **kw):
    q = query.lower()
    if "from appointments" in q:
        name = str(kw.get("patient_name") or "").lower()
        return [dict(v) for v in VISITS if v["name"].lower() == name]
    if "from faqs" in q:
        return FAQS
    if "from services" in q:
        return []
    if "from specialties" in q:
        return [{"name": d["specialty"]} for d in DOCTORS]
    if "from doctors" in q:
        if "id" in kw:
            return [d for d in DOCTORS if d["id"] == kw["id"]]
        return DOCTORS
    return []


def _one(db, query, **kw):
    q = query.lower()
    if "from appointments" in q:
        for v in VISITS:
            if kw.get("ref") == v["voice_reference"] and \
                    str(kw.get("patient_name") or "").lower() == v["name"].lower():
                return dict(v)
        return None
    if "from faqs" in q:
        for faq in FAQS:
            if faq["question"].lower() == str(kw.get("question", "")).lower():
                return {"answer": faq["answer"]}
    return None


def _find_doctors(db, text):
    text = text.lower()
    if "skin" in text or "dermatology" in text:
        return [DOCTORS[1]]
    if "general" in text or "checkup" in text:
        return [DOCTORS[0]]
    return []


@pytest.fixture(autouse=True)
def stubbed(monkeypatch):
    VISITS[:] = [visit()]
    for module in (dialogue, matching, directory, clinic_questions):
        if hasattr(module, "rows"):
            monkeypatch.setattr(module, "rows", _rows)
        if hasattr(module, "one"):
            monkeypatch.setattr(module, "one", _one)
    monkeypatch.setattr(matching, "active_doctors", lambda db: DOCTORS)
    monkeypatch.setattr(
        matching, "slots",
        lambda db, doctor_id, day, patient=None: [
            datetime.combine(day, time(10, 0)),
            datetime.combine(day, time(12, 0)),
        ],
    )
    monkeypatch.setattr(dialogue, "find_doctors", _find_doctors)
    monkeypatch.setattr(directory, "active_doctors", lambda db: DOCTORS)
    monkeypatch.setattr(dialogue, "contact", lambda db: "+92 300 1234567")
    monkeypatch.setattr(dialogue, "answer", lambda text, faqs: None)
    monkeypatch.setattr(dialogue, "save_patient", lambda db, s: {"id": 99})
    monkeypatch.setattr(dialogue, "reserve",
                        lambda *a, **kw: {"id": 123, "voice_reference": "123456789"})
    monkeypatch.setattr(intent, "predict", lambda text: {
        "intent": "other", "confidence": 0.1, "model": "stub", "low": True,
        "alternatives": [], "margin": 0.0})
    monkeypatch.setattr(intent, "llm_interpret", lambda text: None)


def make_call(**extra):
    call = {"id": 1, "channel": "Browser", "state": {}, "transcript": [],
            "outcome": "In progress", **extra}
    db = FakeDB()

    def say(text):
        reply = dialogue.respond(db, call, text)
        call["transcript"].append({"role": "Caller", "text": text})
        entry = {"role": "AI", "text": reply, "intent": call.get("intent")}
        if call.get("caller_prompt"):
            entry["caller_prompt"] = True
        call["transcript"].append(entry)
        return reply

    return call, say


@pytest.mark.parametrize("phrase", [
    "check my previous appointment",
    "meri previous appointment check karo",
    "meri appointment kab hai",
    "when is my appointment",
    "appointment confirm hai kya",
    "kis doctor ke paas meri appointment hai",
    "main ne appointment li thi us ka batao",
    "kal wali appointment check kar dein",
])
def test_check_phrasings_start_check_flow(phrase):
    call, say = make_call()
    reply = say(phrase)
    assert "reference" in reply.lower()
    assert "mobile" not in reply.lower()
    assert call["state"]["action"] == "check"


def test_check_by_reference_and_name_no_mobile():
    call, say = make_call()
    say("meri appointment check karo")
    assert "full name" in say("123456789").lower()
    reply = say("Mariyam Fatima")
    assert "Dr Sara Khan" in reply
    assert "Dermatology" in reply
    assert "Status: Booked" in reply
    assert "3,000 rupees" in reply
    assert "reschedule" in reply.lower() and "cancel" in reply.lower()


def test_check_then_reschedule_offer_works():
    call, say = make_call()
    say("check my appointment")
    say("123456789")
    say("Mariyam Fatima")
    reply = say("reschedule kar dein")
    assert "day" in reply.lower() or "time" in reply.lower()
    assert call["state"]["action"] == "reschedule"


def test_forgotten_reference_reschedule_by_name_and_age():
    # Mubashir's exact live scenario, English then Roman Urdu.
    call, say = make_call()
    assert "reference" in say("I want to reschedule my appointment").lower()
    reply = say("I don't remember the reference number, my name is Mariyam Fatima")
    assert "age" in reply.lower() or "how old" in reply.lower()
    assert "reference" not in reply.lower().split("how old")[0][-40:]
    reply = say("twenty")
    assert "day" in reply.lower() or "time" in reply.lower()
    assert call["state"]["action"] == "reschedule"

    call, say = make_call()
    say("meri appointment reschedule kar dein")
    reply = say("reference yaad nahi, mera naam Mariyam Fatima hai")
    assert "how old" in reply.lower()
    reply = say("bees saal")
    # Age words may need English; either it proceeds or asks age once more,
    # never the reference again.
    assert "reference" not in reply.lower() or "day" in reply.lower()


def test_name_instead_of_reference_is_used_not_looped():
    call, say = make_call()
    say("cancel my appointment")
    reply = say("Mariyam Fatima")
    assert "how old" in reply.lower()
    reply = say("twenty")
    assert "cancel" in reply.lower() and "confirm" in reply.lower()


def test_wrong_reference_generic_failure_with_alternatives():
    call, say = make_call()
    say("check my appointment")
    say("987654321")
    reply = say("Mariyam Fatima")
    assert "couldn't verify" in reply.lower()
    assert "name and age" in reply.lower()
    assert "staff" in reply.lower()
    # Retry by name and age from the failure menu.
    assert "full name" in say("find it by name and age").lower()
    say("Mariyam Fatima")
    assert "Dr Sara Khan" in say("twenty")


def test_multiple_matches_are_listed_for_choice():
    later = visit(id=8, voice_reference=222222222, doctor="Noor Ali",
                  doctor_id=1, specialty="General Medicine", doctor_fee=2000,
                  starts=datetime.combine(now().date() + timedelta(days=3),
                                          time(12, 0), tzinfo=now().tzinfo))
    VISITS[:] = [visit(), later]
    call, say = make_call()
    say("meri appointment check karo")
    say("reference bhool gaya")
    say("Mariyam Fatima")
    reply = say("twenty")
    assert "more than one" in reply.lower()
    assert "Sara Khan" in reply and "Noor Ali" in reply
    assert "Dr Noor Ali" in say("the second one")


def test_past_appointment_says_so_and_offers_new_booking():
    VISITS[:] = [visit(status="Completed",
                       starts=datetime.combine(now().date() - timedelta(days=2),
                                               time(10, 0), tzinfo=now().tzinfo))]
    call, say = make_call()
    say("check my previous appointment")
    say("123456789")
    reply = say("Mariyam Fatima")
    assert "completed" in reply.lower()
    assert "new appointment" in reply.lower()


def test_vague_opening_gets_spoken_menu_and_number_choice():
    call, say = make_call()
    reply = say("hello, mujhe kuch poochna hai")
    assert "book" in reply.lower() and "check" in reply.lower()
    assert "reschedule" in reply.lower() and "cancel" in reply.lower()
    assert "reference" in say("two").lower()
    assert call["state"]["action"] == "check"


def test_unclear_turn_offers_menu_not_loop():
    call, say = make_call()
    reply = say("hmm woh cheez wala kaam")
    assert "five things" in reply.lower()
    assert "reference" in say("check appointment").lower()


def test_doctor_se_milna_and_checkup_start_booking():
    for phrase in ("doctor se milna hai", "checkup karwana hai"):
        call, say = make_call()
        reply = say(phrase)
        assert call["state"].get("action") == "book"
        assert "reference" not in reply.lower()


def test_phone_booking_offers_caller_id_last_four():
    call, say = make_call(channel="Telephone", incoming_phone="+923451234567")
    say("I want to book an appointment")
    say("I have a skin rash")
    say("tomorrow")
    say("the first one")
    reply = say("Mariyam Fatima")
    assert "calling from" in reply.lower()
    assert "five six seven" in reply.lower() or "4567" in reply
    reply = say("yes")
    assert "how old" in reply.lower()
    recap = say("twenty")
    assert "ending in" in recap.lower()
    assert "Booked" in say("yes")


def test_phone_booking_caller_id_no_means_manual_entry():
    call, say = make_call(channel="Telephone", incoming_phone="+923451234567")
    say("I want to book an appointment")
    say("I have a skin rash")
    say("tomorrow")
    say("the first one")
    say("Mariyam Fatima")
    reply = say("no, use a different number")
    assert "mobile number" in reply.lower()
