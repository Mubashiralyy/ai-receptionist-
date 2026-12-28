"""Public directory and read-only browser receptionist."""

import re

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from rag.retrieval.search import answer

from .auth import DB, check_rate
from .conversation import finish, prompt
from .database import one, rows
from .dialogue import (
    MEDICAL_REPLY,
    contact_request,
    medical_question,
    service_details,
    urgent,
)
from .intent import classify
from .records import HOURS, contact
from .safety import emergency

router = APIRouter(prefix="/api/clinic")

# Only these clinic FAQs are available to guests. Staff may add other entries.
PUBLIC_FAQS = (
    HOURS,
    "Do you open on Sunday?",
    "What time should I arrive?",
    "Can I walk in without an appointment?",
    "What is your cancellation policy?",
    "What should I bring?",
    "Which payment methods do you accept?",
    "Are tests included in consultation prices?",
    "Do you offer video consultations?",
    "Which languages can staff speak?",
    "Is there a wheelchair accessible entrance?",
    "Is parking available?",
    "Do I need a referral?",
)


def directory(db):
    return rows(db, "select name,description,fee from services order by name")


def specialties(db):
    return rows(
        db,
        """select s.name, s.description, min(d.fee) as low, max(d.fee) as high
        from specialties s left join doctors d on d.specialty_id=s.id and d.active
        group by s.id order by s.id""",
    )


@router.get("")
def clinic(db=DB):
    opening = one(db, "select answer from faqs where question=:q", q=HOURS)
    hours = opening["answer"] if opening else None
    # Abbreviate regular weekly hours. Preserve custom announcements as written.
    schedule = re.fullmatch(
        r"Reception is open (\w+) through (\w+) from (\d+) (am|pm) to (\d+) (am|pm), Pakistan time\.",
        hours or "",
    )
    if schedule:
        first, last, start, morning, end, evening = schedule.groups()
        hours = f"{first[:3]} – {last[:3]}  ·  {start}:00 {morning} – {end}:00 {evening} PKT"
    return {
        "phone": contact(db),
        "hours": hours,
        "specialties": specialties(db),
        "services": directory(db),
    }


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=600, pattern=r"\S")


def inquiry(db, text, call):
    if emergency(text):
        return urgent({})
    if medical_question(text):
        return MEDICAL_REPLY
    if contact_request(text):
        phone = contact(db)
        return (
            f"Call MediCare on {phone}."
            if phone
            else "Please use the browser receptionist for clinic information."
        )
    if re.search(
        r"\b(?:book|cancel|reschedule|move|schedule|change|find my|my appointment|my records|message|callback)\b",
        text,
    ):
        phone = contact(db)
        route = f"call {phone}" if phone else "contact reception"
        return f"Please {route} for personal requests. I can only answer general questions here."
    if re.search(r"\b(?:privacy|store|save|collect|record)\b", text):
        return "This chat does not save questions in the clinic database. Your browser may send audio to a speech provider. Please keep personal details out of the chat."
    services = directory(db)
    detail = service_details(
        sorted(services, key=lambda item: -len(item["name"])), text, public=True
    )
    if detail:
        return detail
    if re.search(r"\b(?:services|procedures|tests)\b", text) and "included" not in text:
        return "Our services include " + ", ".join(s["name"] for s in services) + "."
    departments = specialties(db)
    for s in departments:
        if s["name"].lower() in text:
            reply = f"{s['name']}. {s['description']}."
            if s["low"] is not None:
                price = f"{s['low']:,}"
                if s["high"] != s["low"]:
                    price += f" to {s['high']:,}"
                reply += f" Consultation fees are {price} rupees."
            return reply
    if re.search(r"specialt|specialit|department|doctors", text):
        return (
            "Our specialties include " + ", ".join(s["name"] for s in departments) + "."
        )
    if re.search(r"\b(?:hours|timings|open|close|closed|closing|opening)\b", text):
        text = "Do you open on Sunday?" if "sunday" in text else HOURS
    intent = classify(call, text.lower().strip(" .!?,"))
    if intent == "emergency":
        return urgent(call)
    if intent in ("greeting", "wellbeing", "thanks"):
        return prompt(call, intent)
    if intent == "identity":
        return "I'm MediCare's AI receptionist. How can I help?"
    faqs = rows(
        db,
        "select question,answer from faqs where question=any(:questions) order by id",
        questions=list(PUBLIC_FAQS),
    )
    return (
        answer(text, faqs)
        or "I can help with clinic hours, specialties and services. For a fee, please name the service or specialty."
    )


@router.post("/ask")
def ask(question: Question, request: Request, db=DB):
    check_rate(("clinic", request.client.host if request.client else None), 30)
    call = {}
    reply = inquiry(db, question.text.lower().strip(), call)
    if call.get("goal"):
        db.rollback()
        reply, _ = finish(call, reply)
    return {"reply": reply}


class Lookup(BaseModel):
    reference: str = Field(min_length=1, max_length=20)
    mobile: str = Field(min_length=7, max_length=20)


def _mobile(value):
    digits = re.sub(r"\D", "", value)
    if digits.startswith("0092"):
        digits = digits[2:]
    if digits.startswith("92") and len(digits) == 12:
        return "+" + digits
    if digits.startswith("0") and len(digits) == 11:
        return "+92" + digits[1:]
    if len(digits) == 10 and digits.startswith("3"):
        return "+92" + digits
    return None


@router.post("/lookup")
def lookup(body: Lookup, request: Request, db=DB):
    """Patient appointment lookup: reference + booking mobile, essentials only.

    Rate limited per caller; a mismatch never reveals which part was wrong.
    """
    check_rate(("lookup", request.client.host if request.client else None), 10)
    reference = re.sub(r"\D", "", body.reference)
    mobile = _mobile(body.mobile)
    found = None
    if reference.isdigit() and mobile:
        found = one(
            db,
            """select a.voice_reference reference, a.starts, a.status,
                      d.name doctor, d.fee, s.name specialty, p.name patient
               from appointments a
               join doctors d on d.id = a.doctor_id
               join specialties s on s.id = d.specialty_id
               join patients p on p.id = a.patient_id
               where a.voice_reference = :ref and p.phone = :phone""",
            ref=int(reference),
            phone=mobile,
        )
    if not found:
        return {
            "found": False,
            "message": "We could not find an appointment with that reference and mobile number. Please check both and try again.",
        }
    return {"found": True, "appointment": found}
