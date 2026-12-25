"""Clinic call state, verified facts and the only path to appointment changes."""

import re
from datetime import date, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from rag.retrieval.search import answer

from .booking import change, reserve
from .clinic_questions import clinic_answer, clinic_topic
from .conversation import prompt
from .database import now, one, rows, settings
from .intent import OPERATIONS, classify, social_topic
from .matching import (
    FLEXIBLE,
    active_doctors,
    choose_doctor,
    departments,
    find_doctors,
    offer,
    remember_period,
)
from .records import HOURS, contact, phone
from .safety import emergency

GREETING = "Welcome to MediCare. I'm the AI receptionist. We save a transcript. How can I help?"
DATE = "Which day and time work for you? You can also say next available."
DIGITS = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
        ],
        "0123456789",
    )
)


def digits(text):
    return re.sub(
        r"\D",
        "",
        re.sub(r"\b(" + "|".join(DIGITS) + r")\b", lambda m: DIGITS[m[0]], text),
    )


def parse_day(text, birth=False):
    today = now().date()
    if not birth:
        if "tomorrow" in text or "kal" in text.split():
            return today + timedelta(days=1)
        if "today" in text or "aaj" in text.split():
            return today
        for i, day in enumerate(
            [
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            ]
        ):
            if day in text:
                return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    cleaned = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", text.replace(",", ""))
    for pattern, fmt in [
        (r"\d{4}-\d{1,2}-\d{1,2}", "%Y-%m-%d"),
        (r"\d{1,2}/\d{1,2}/\d{4}", "%d/%m/%Y"),
        (r"\d{1,2} [a-z]+ \d{4}", "%d %B %Y"),
        (r"[a-z]+ \d{1,2} \d{4}", "%B %d %Y"),
    ]:
        match = re.search(pattern, cleaned)
        if match:
            try:
                return datetime.strptime(match[0], fmt).date()
            except ValueError:
                continue


def recap(s):
    s["step"] = "confirm"
    start = datetime.fromisoformat(s["starts"])
    return f"Please confirm. {s['action'].capitalize()} the appointment for {s['name']} with Dr {s['doctor_name']} on {start:%d %B %Y at %I:%M %p}, Pakistan time. Say yes to confirm or no to stop."


def verify_visit(db, call):
    s = call["state"]
    a = one(
        db,
        """select a.id,a.patient_id,a.doctor_id,a.starts,p.name,d.name doctor from appointments a
    join doctors d on d.id=a.doctor_id join patients p on p.id=a.patient_id
    where a.id=:ref and p.phone=:phone and p.dob=:dob and a.starts>now() and a.status in ('Booked','Confirmed')""",
        ref=s["ref"],
        phone=s["phone"],
        dob=s["dob"],
    )
    if not a:
        s.clear()
        return "I couldn't verify that request. No changes made. Please ask for staff assistance."
    s.update(
        patient=a["patient_id"],
        doctor=a["doctor_id"],
        doctor_name=a["doctor"],
        name=a["name"],
        starts=a["starts"].isoformat(),
        expected=a["starts"].isoformat(),
    )
    if s["action"] == "cancel":
        return recap(s)
    s["step"] = "date"
    if s.get("day"):
        return offer(db, call, date.fromisoformat(s["day"]))
    return DATE


def commit_request(db, s, call):
    try:
        with db.begin_nested():
            if s["action"] == "book":
                p = one(
                    db,
                    """insert into patients(name,phone,dob) values(:name,:phone,:dob)
                    on conflict(phone,dob) do update set name=patients.name
                    where lower(patients.name)=lower(excluded.name) and patients.active returning id""",
                    name=s["name"],
                    phone=s["phone"],
                    dob=s["dob"],
                )
                if not p:
                    raise HTTPException(409)
                a = reserve(
                    db,
                    s["doctor"],
                    p["id"],
                    datetime.fromisoformat(s["starts"]),
                    "AI " + call["channel"].lower(),
                    uuid4(),
                    call["id"],
                )
            else:
                cancel = s["action"] == "cancel"
                a = change(
                    db,
                    s["ref"],
                    "Cancelled" if cancel else None,
                    None if cancel else datetime.fromisoformat(s["starts"]),
                    expected=datetime.fromisoformat(s["expected"]),
                )
    except (HTTPException, IntegrityError):
        call["outcome"] = "Change declined"
        return "I couldn't complete that request. No changes made. Please try another slot or contact staff."
    word = {"book": "Booked", "cancel": "Cancelled", "reschedule": "Rescheduled"}[
        s["action"]
    ]
    call["outcome"] = word
    return f"{word}. Your appointment reference is {a['id']}. Thank you for calling MediCare."


def urgent(call):
    call.update(outcome="Emergency advice", escalated=True)
    number = f" on {settings.emergency_number}" if settings.emergency_number else ""
    return (
        "Contact local emergency services"
        + number
        + " immediately or go to the nearest emergency department now. Do not wait for this clinic. I cannot dispatch help."
    )


MEDICAL_REPLY = "I can only help with clinic administration. Please ask a qualified clinician about medical care."


def medical_question(text):
    return re.search(
        r"diagnos|(?<!general )medicine|prescri|treatment|should i take|medical advice|dosage|antibiotic|"
        r"what (?:disease|illness|condition|do i have|should i do|are the symptoms)|do i have\b|how (?:do i|to) (?:treat|cure)",
        text,
    )


def contact_request(text):
    return re.search(
        r"\b(?:contact number|phone number|telephone number|clinic number|call you|contact you|your number|contact reception)\b",
        text,
    )


# A short answer to the current question belongs to that step. A new question
# can interrupt it, but never counts as a choice, identity field or confirmation.
INTERRUPTION = re.compile(
    r"\b(?:how much|fee[s]?|charge[s]?|cost|price|parking|hours|timings|"
    r"contact number|cancel|reschedule|rebook|change my|book a|human|operator|speak to staff|"
    r"leave a message|how are you|who are you|where is|what is|what are|do you|can you|kitn\w*)\b"
)
PERSONAL = {
    "ref": "Please give your booking reference.",
    "name": "Please say the patient's full name.",
    "phone": "Please give the patient's mobile number.",
    "dob": "Please give the patient's date of birth, including the year.",
    "confirm": "Please say yes to confirm the details I read back, or no to stop.",
}


# These interruptions never select a slot, enter a name, or confirm an action.
RESUME = {
    "date": "What day and time would work for you?",
    "slot": "Which of those times works for you?",
    "concern": "What's the main reason for your visit?",
    "doctor": "What's the main reason for your visit?",
    "details": "Which kind of visit are you asking about?",
    "visit": "Would you like me to check appointment times?",
    "message": "What message would you like to leave for staff?",
    **PERSONAL,
}


def aside(call, topic, step):
    history = call.get("transcript", [])
    last = history[-1] if history else {}
    previous = history[-2].get("intent") if len(history) >= 2 else None
    call["intent"] = topic
    resume_line = RESUME.get(step, "How can I help you?")
    if topic == "pause":
        return "Of course. Take your time. I'm here when you're ready."
    if topic == "repeat":
        # Only repeat the receptionist's previous words, never run the previous turn again.
        if last.get("role") == "AI" and last.get("text") and step not in PERSONAL:
            return last["text"]
        return resume_line
    if topic == "audio_issue":
        return "Sorry about that. I'll keep it short. " + resume_line
    if topic == "identity":
        return "I'm MediCare's AI receptionist. " + resume_line
    if topic == "greeting" and step:
        topic = "connection"
    if step in (None, "concern", "date", "slot"):
        call["casual"] = topic
    if topic == "connection" and previous in ("greeting", "connection", "audio_issue"):
        call["check_audio"] = True
        return "I'm still here and I can hear you. Can you hear me now?"
    response = {
        "connection": "Yes, I can hear you. I'm here.",
        "wellbeing": "I'm doing well, thanks for asking!",
        "thanks": "You're welcome!",
    }[topic]
    return response + " " + resume_line


# A question may arrive without punctuation. Preserve real choices such as
# "Monday afternoon?" and "the first one?" while routing side questions.
QUESTION = re.compile(
    r"\b(?:where|when|which|who|why|what|how|tell me|could you|could i|"
    r"may i|can i|let me know|want to know|like to know|are there|is there|explain)\b"
)
SCHEDULING = {"slot", "date", "concern", "doctor"}
PAUSE_FOR_INFO = re.compile(
    r"(?:(?:i )?(?:just |only )?(?:want(?:ed)? to|wanna|would like to|need to|can i|may i) )?"
    r"(?:know|ask)(?: you)?(?: about)?(?: something| a question| a few things)?(?: first| about)?"
)


def scheduling_answer(text, raw):
    if INTERRUPTION.search(text) or contact_request(text):
        return False
    if not (raw.endswith("?") or QUESTION.search(text)):
        return True
    if re.search(r"\b(?:where|why|who|tell me|know about)\b", text):
        return False
    return bool(
        parse_day(text)
        or FLEXIBLE.search(text)
        or re.search(
            r"\b(?:morning|afternoon|evening|first|second|third|fourth|\d{1,2}(?::\d\d)?\s*[ap]\.?m)\b",
            text,
        )
    )


def respond(db, call, raw):
    for key in ("intent", "prediction", "facts", "goal", "casual", "check_audio"):
        call.pop(key, None)
    text = raw.lower().strip(" .!?,")
    s = call["state"]
    step = s.get("step")
    if emergency(raw):
        return urgent(call)
    if text in ("goodbye", "bye", "thank you bye", "end call", "allah hafiz"):
        call["outcome"] = "Ended"
        return "Thank you for calling MediCare. Goodbye."
    history = call.get("transcript", [])
    if history and history[-1].get("check_audio"):
        # A yes or no here is about sound, never permission to book or cancel.
        if re.fullmatch(
            r"(?:yes|yeah|yep|okay|ok|sure|i can|yes i can|yes i can hear you|i can hear you)(?: now)?",
            " ".join(re.findall(r"\w+", text)),
        ):
            call["intent"] = "audio_restored"
            return "Great. " + RESUME.get(step, "How can I help you?")
        if text in ("no", "nope", "not yet"):
            call["intent"] = "audio_issue"
            return "Sorry the sound is unclear. You can also use the clinic's browser chat."
    if text in (
        "no",
        "no thanks",
        "stop",
        "start over",
        "never mind",
        "cancel request",
        "cancel this request",
    ):
        s.clear()
        return "I stopped that request. How else may I help?"
    if medical_question(text):
        s.clear()
        return MEDICAL_REPLY
    topic = social_topic(text)
    if topic and (step or topic in {"connection", "audio_issue", "pause", "repeat"}):
        if not step:
            classify(call, text)
        return aside(call, topic, step)
    # Explicit clinic inquiries can interrupt any step, including identity
    # collection. Only the observed caller's answer can move the booking on.
    inquiry = clinic_topic(text)
    previous_topic = history[-2].get("intent") if len(history) >= 2 else None
    if previous_topic == "clinic_overview" and re.fullmatch(
        r"(?:can you )?(?:tell me more|what else|more information)(?: about (?:it|that))?",
        text,
    ):
        inquiry = "clinic_overview"
    if inquiry:
        if classify(call, text) == "emergency":
            return urgent(call)
        more = inquiry == "clinic_overview" and previous_topic == inquiry
        call["intent"] = "service_information" if more else inquiry
        return clinic_answer(db, inquiry, more=more)
    if step and re.fullmatch(r"(?:like|um+|uh+|so|well|actually|let me think)", text):
        call["intent"] = "pause"
        return "Go ahead, I'm listening."
    if step and PAUSE_FOR_INFO.fullmatch(text):
        call["intent"] = "clinic_question"
        return "Of course. What would you like to know?"
    if step in {"slot", "date"}:
        if re.fullmatch(
            r"(?:i )?(?:(?:just|only) )?(?:want to|wanna|would like to) (?:just )?(?:visit|come in|come for (?:a )?visit|go for (?:a )?visit)(?: the clinic)?",
            text,
        ):
            call["intent"] = "walk_in"
            return clinic_answer(db, "walk_in")
        if (
            re.search(
                r"\b(?:not sure|don't know|don’t know|do not know|haven't decided|no idea)\b",
                text,
            )
            and not QUESTION.search(text)
            and not parse_day(text)
        ):
            call["intent"] = "offer_earliest"
            return "We can leave the date open. Would you like me to check the earliest available times?"
        if previous_topic == "offer_earliest" and text in {
            "yes",
            "yes please",
            "sure",
            "ok",
            "okay",
        }:
            remember_period(s, "next available")
            return offer(db, call, None, flexible=True)
    if step == "message":
        call.update(message=raw, outcome="Message recorded", escalated=True)
        return "Your message is saved for staff review. I have not transferred the call. Goodbye."
    if step in SCHEDULING:
        if scheduling_answer(text, raw):
            remember_period(s, text)
            return continue_step(db, call, text)
    elif step and not (
        INTERRUPTION.search(text)
        or QUESTION.search(text)
        or raw.endswith("?")
        or contact_request(text)
    ):
        return continue_step(db, call, text)

    intent = classify(call, text)
    call["intent"] = intent
    if intent == "emergency":
        return urgent(call)
    if step and intent == "clarify_action" and not QUESTION.search(text):
        s.clear()
        return prompt(
            call, "clarify_action", "I stopped the pending request. No changes made."
        )
    # A brief reason by itself is not authorization to book or a diagnosis.
    if (
        not step
        and departments(text)
        and intent in {"other", "clarify", "clarify_action", "human_assistance"}
        and not re.search(
            r"\b(?:cancel|reschedule|change|move|staff|human|operator|not|never|don't)\b",
            text,
        )
        and re.search(r"\b(?:i|my|me|have|need|hurts?|appointment|visit|pain)\b", text)
    ):
        matches = find_doctors(db, text)
        if matches:
            s.clear()
            s.update(step="visit", suggestions=[m["id"] for m in matches])
            remember_period(s, text)
            day = parse_day(text)
            if day:
                s["day"] = day.isoformat()
            return "Would you like me to check appointment times for that concern?"
    if intent == "human_assistance" and not contact_request(text):
        s.clear()
        s["step"] = "message"
        return "I can save a message for staff. Please include a callback number. Live transfer is unavailable."

    # Questions about a policy or the clinic must not start a personal workflow.
    info = information(db, call, text, intent)
    if info:
        if step == "date":
            return info
        return resume(call, info)
    if step:
        if (
            step in SCHEDULING
            and (QUESTION.search(text) or raw.endswith("?"))
            and intent not in OPERATIONS
        ):
            return "I couldn't match that to our clinic information. Are you asking about directions, hours or services?"
        if intent in OPERATIONS:
            return "There's a request in progress. Say start over to change it. No changes have been made."
        if intent == "wellbeing":
            return resume(call, "I'm doing well, thanks for asking!")
        return resume(
            call, "I didn't catch that. You can say start over to change your request."
        )
    if intent in (
        "greeting",
        "wellbeing",
        "thanks",
        "other",
        "clarify",
        "clarify_action",
    ):
        return prompt(call, intent)
    if intent in ("cancel_appointment", "reschedule_appointment"):
        day = parse_day(text) if intent == "reschedule_appointment" else None
        s.clear()
        s.update(
            step="ref", action=OPERATIONS[intent], day=day.isoformat() if day else None
        )
        remember_period(s, text)
        return PERSONAL["ref"]
    if intent in ("book_appointment", "doctor_availability"):
        day = parse_day(text)
        doctors = contextual_doctors(db, s, text)
        s.clear()
        s.update(action="book", step="concern", day=day.isoformat() if day else None)
        remember_period(s, text)
        return choose_doctor(db, call, doctors, day, text)
    if intent in ("consultation_fees", "doctor_information"):
        s.update(step="details", purpose=intent)
        return prompt(call, "concern")
    return prompt(call, "clarify")


def resume(call, facts):
    step = call["state"].get("step")
    if step in PERSONAL:
        return facts + " " + PERSONAL[step]
    if step == "visit":
        return facts + " Would you like me to check appointment times?"
    return prompt(
        call, "concern" if step in {"details", "doctor"} else step or "info", facts
    )


def contextual_doctors(db, s, text):
    doctors = find_doctors(db, text)
    previous = s.get("doctor") or s.get("last_doctor")
    if not doctors and s.get("candidates") and not s.get("doctor"):
        return [d for d in active_doctors(db) if d["id"] in s["candidates"]]
    if not doctors and previous:
        doctors = rows(
            db,
            """select d.*,s.name specialty from doctors d
            join specialties s on s.id=d.specialty_id where d.id=:id and d.active""",
            id=previous,
        )
    return doctors


def doctor_info(s, doctors, intent):
    if not s.get("step") and len(doctors) == 1:
        s["last_doctor"] = doctors[0]["id"]
    if intent == "consultation_fees":
        return (
            ". ".join(f"Dr {d['name']} charges {d['fee']} rupees" for d in doctors)
            + "."
        )
    return (
        ". ".join(
            f"Dr {d['name']}, {d['specialty']}, {d['qualifications']}, {d['experience']} years of experience"
            for d in doctors
        )
        + "."
    )


def service_details(services, text, *, public=False):
    for item in services:
        name = item["name"]
        if name.lower() in text or (
            name == "Complete blood count" and re.search(r"\bcbc\b", text)
        ):
            fee = f"{item['fee']:,}" if public else str(item["fee"])
            return f"{name}. {item['description']}. The fee is {fee} rupees."


def information(db, call, text, intent):
    s = call["state"]
    if contact_request(text):
        number = contact(db)
        return (
            f"Call MediCare on {number}."
            if number
            else "Please ask reception for contact information."
        )
    if intent == "identity":
        return "I'm MediCare's AI receptionist."
    if re.search(
        r"\b(?:policy|how do i cancel|how do i reschedule|parking|wheelchair|lift|pharmacy|ramp|wi-fi|washroom|entrance|car park|interpreter|insurance|receipt|payment|cash|email|holiday|prayer|public transport|sunday|sundays)\b",
        text,
    ):
        query = "Do you open on Sunday?" if "sunday" in text else text
        found = faq(db, query)
        if found:
            return found
    if intent in (
        "wellbeing",
        "greeting",
        "thanks",
        "clarify_action",
        "cancel_appointment",
        "reschedule_appointment",
    ):
        return None
    services = rows(
        db, "select name,fee,description from services order by length(name) desc"
    )
    details = service_details(services, text)
    if details:
        return details
    if intent in ("book_appointment", "doctor_availability"):
        return None
    if intent == "clinic_timings":
        return faq(db, HOURS)
    if intent == "location_information":
        if re.search(
            r"\b(address|location|located|where|directions|reach|kahan|pata)\b", text
        ):
            return faq(db, "Where is the clinic located?")
        return None
    if intent == "specialty_information":
        return (
            "Our departments include "
            + ", ".join(
                r["name"]
                for r in rows(db, "select name from specialties order by name")
            )
            + "."
        )
    if intent == "service_information" and not re.search(
        r"\b(?:lab|laboratory|reports?|pharmacy)\b", text
    ):
        return "Services include " + ", ".join(r["name"] for r in services) + "."
    if intent == "doctor_information" and re.search(
        "list|your doctors|who works|names", text
    ):
        return (
            "Our doctors include "
            + ", ".join(
                r["name"]
                for r in rows(db, "select name from doctors where active order by name")
            )
            + "."
        )
    docs = (
        contextual_doctors(db, s, text)
        if intent in ("consultation_fees", "doctor_information")
        else find_doctors(db, text)
    )
    if docs:
        return doctor_info(s, docs, intent)
    if intent not in ("consultation_fees", "doctor_information"):
        return faq(db, text)


def faq(db, text):
    return answer(text, rows(db, "select question,answer from faqs order by id"))


def continue_step(db, call, text):
    s = call["state"]
    step = s["step"]
    if step == "confirm":
        if text not in (
            "yes",
            "yes please",
            "i confirm",
            "confirm",
            "yes confirm",
            "yes i confirm",
            "ji haan",
            "haan",
        ):
            return PERSONAL["confirm"]
        return commit_request(db, s, call)
    if step == "ref":
        ref = digits(text)
        if not 1 <= len(ref) <= 9:
            return "Please say the numeric booking reference."
        s.update(ref=int(ref), step="phone")
        return "What is the registered mobile number?"
    if step == "phone":
        try:
            s["phone"] = phone(digits(text))
        except ValueError:
            return "Please give a Pakistani mobile number starting with zero three or plus ninety two."
        s["step"] = "dob"
        return PERSONAL["dob"]
    if step == "dob":
        dob = parse_day(text, True)
        if not dob or not date(1900, 1, 1) <= dob <= now().date():
            return "Please give a valid birth date like 5 January 1999."
        s["dob"] = dob.isoformat()
        return recap(s) if s["action"] == "book" else verify_visit(db, call)
    if step == "name":
        name = re.sub(r"^(?:my name is|i am|i'm|it is|this is) ", "", text).title()
        if not re.fullmatch(r"[^\W\d_][^\d_]{1,79}", name) or len(name.split()) < 2:
            return PERSONAL["name"]
        s.update(name=name, step="phone")
        return PERSONAL["phone"]
    if step == "visit":
        if not re.search(
            r"\b(?:yes|okay|sure|please|book|appointment|haan)\b", text
        ) and not parse_day(text):
            return "Say yes to check appointment times or no to stop."
        suggestions = s.pop("suggestions")
        docs = [d for d in active_doctors(db) if d["id"] in suggestions]
        s.update(action="book", step="concern")
        remember_period(s, text)
        day = parse_day(text) or (
            date.fromisoformat(s["day"]) if s.get("day") else None
        )
        return choose_doctor(db, call, docs, day, text)
    if step == "slot":
        if FLEXIBLE.search(text):
            return offer(db, call, None, flexible=True)
        if "another date" in text or "another day" in text:
            s["step"] = "date"
            return prompt(call, "date")
        if day := parse_day(text):
            return offer(db, call, day)
        if re.search(r"\b(morning|afternoon|evening)\b", text) and s.get("day"):
            return offer(db, call, date.fromisoformat(s["day"]))
        chosen = None
        for i, ordinal in enumerate(["first", "second", "third", "fourth"]):
            if re.search(rf"\b{ordinal}\b", text) and len(s["choices"]) > i:
                chosen = s["choices"][i]
        compact = re.sub(r"[\s.]", "", text)
        for value in s["choices"]:
            t = datetime.fromisoformat(value)
            variants = [t.strftime(fmt).lower() for fmt in ("%H:%M", "%I:%M%p")]
            if t.minute == 0:
                variants.append(t.strftime("%I%p").lower())
            if any(compact in (v, v.lstrip("0")) for v in variants):
                chosen = value
        if (
            not chosen
            and "minute" in s
            and re.search(r"\b[ap]\.?\s*m\b|\d[ap]m\b", text)
        ):
            return offer(db, call, date.fromisoformat(s["day"]))
        if not chosen:
            return "Please say first, second, or the exact time with AM or PM."
        s["starts"] = chosen
        if s["action"] == "reschedule":
            return recap(s)
        s["step"] = "name"
        return PERSONAL["name"]
    if step == "date":
        day = parse_day(text)
        if (
            not day
            and not FLEXIBLE.search(text)
            and not s.get("period")
            and "minute" not in s
        ):
            history = call.get("transcript", [])
            if len(history) >= 2 and history[-2].get("intent") == "date_clarification":
                call["intent"] = "clinic_question"
                return "Let's pause scheduling. What would you like to ask me instead?"
            call["intent"] = "date_clarification"
            return "You can give me a day, ask for the next opening, or ask a clinic question."
        return offer(db, call, day, flexible=bool(FLEXIBLE.search(text)))
    doctors = find_doctors(db, text)
    if step == "details" and doctors:
        intent = s["purpose"]
        s.clear()
        return resume(call, doctor_info(s, doctors, intent))
    if step in {"doctor", "concern"}:
        day = parse_day(text) or (
            date.fromisoformat(s["day"]) if s.get("day") else None
        )
        return choose_doctor(db, call, doctors, day, text)
    return "I can check fees or qualifications by department. Say general medicine, skin, dental, or ask for staff."
