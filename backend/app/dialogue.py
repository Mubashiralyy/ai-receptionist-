"""Clinic call state, verified facts and the only path to appointment changes."""

import re
from datetime import date, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from rag.retrieval.search import answer

from .booking import change, reserve
from .call_context import draft_question, line_choice, name_and_age, offer_line
from .call_controls import controls, staff_message, wants_to_resume
from .clinic_questions import clinic_answer, clinic_topic
from .conversation import prompt
from .database import now, one, rows, settings
from .directory import roster_question, service_question, take_suggestion
from .intent import OPERATIONS, classify, social_topic
from .language import NAME_INTRO, normalize, patient_name
from .matching import (
    FLEXIBLE,
    active_doctors,
    choose_doctor,
    clinic_openings,
    departments,
    find_doctors,
    offer,
    pick_slot,
    remember_period,
    show_options,
)
from .records import HOURS, contact
from .safety import emergency
from .small_talk import TOPICS, topic_for
from .spoken import (
    PHONE_CHANGE,
    SUFFIX,
    TIME,
    TIME_REQUEST,
    age_years,
    digits,
    local_number,
    phone_entry,
    prefix_edit,
    read_number,
    spoken_choice,
)
from .visit_flow import (
    MORE,
    after_booking,
    begin_group,
    clear_group,
    requested_visits,
    save_patient,
)

GREETING = "Assalam o alaikum, and thank you for calling MediCare Multispecialty Clinic. How may I help you today?"
DATE = "Which day and time work for you? You can also say next available."


def parse_day(text, birth=False):
    today = now().date()
    if not birth:
        if re.search(r"\b(?:parso|parson|day after tomorrow)\b", text):
            return today + timedelta(days=2)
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
    if s["action"] == "book":
        number = ("ending in " + read_number(s["phone"][-4:])) if s.get("from_line") else read_number(local_number(s["phone"]))
        check_start = (
            " I added the zero three at the start, so please check that part."
            if s.get("phone_inferred")
            else ""
        )
        fee = (
            f" The consultation fee is {s['doctor_fee']:,} rupees, payable at the clinic."
            if s.get("doctor_fee")
            else ""
        )
        return (
            f"Please confirm. {s['name']}, age {s['age']}, with Dr {s['doctor_name']} "
            f"on {start:%d %B %Y at %I:%M %p}, Pakistan time. Mobile {number}.{fee}"
            f"{check_start} Say yes to book, or tell me what to change."
        )
    fee = (
        f" The consultation fee is {s['doctor_fee']:,} rupees."
        if s["action"] == "reschedule" and s.get("doctor_fee")
        else ""
    )
    return f"Please confirm. {s['action'].capitalize()} the appointment for {s['name']} with Dr {s['doctor_name']} on {start:%d %B %Y at %I:%M %p}, Pakistan time.{fee} Say yes to confirm or no to stop."


# --- Existing appointments: check, and finding one without a reference -----
# Callers are never asked to dictate a mobile number for these flows: it
# takes too long and recognition mangles it. A reference plus the patient
# name verifies a visit; without a reference, name plus age finds it.

MENU = (
    "I can help with five things: one, book a new appointment; two, check "
    "an existing appointment; three, reschedule; four, cancel; or five, "
    "fees and clinic timings. Which one would you like?"
)

_APPT = r"(?:app?ointments?|booking|visit)"
CHECK_REQUEST = re.compile(
    r"\b(?:check|chek|confirm|verify|see|view|show|status of|details of)\b[^.?!]*\b"
    + _APPT
    + r"\b(?!\s*(?:times?|slots?|availability|openings?))"
    r"|\b(?:my|previous|existing|upcoming|purani|pehli|kal wali|meri)\b[^.?!]*\b"
    + _APPT
    + r"\b[^.?!]*\b(?:check|chek|confirm|details|status|when|kab|kis|what time|which doctor|bata\w*|hai kya)\b"
    r"|\bwhen is my " + _APPT + r"\b"
    r"|\bwhat time is my " + _APPT + r"\b"
    r"|\bwhich doctor\b[^.?!]*\bmy " + _APPT + r"\b"
    r"|\bis my " + _APPT + r" confirmed\b"
    r"|\bmeri " + _APPT + r" kab hai\b"
    r"|\b" + _APPT + r" kab hai(?: meri)?\b"
    r"|\bkis (?:doctor|time|din)\b[^.?!]*\b" + _APPT + r"\b"
    r"|\b" + _APPT + r" confirm hai(?: kya)?\b"
    r"|\b" + _APPT + r" ki details bata\w*\b"
    r"|\bmain ne " + _APPT + r" li thi\b"
    r"|\bmaine " + _APPT + r" li thi\b"
    r"|\breference(?: number)? se check\b"
    r"|\bkal wali " + _APPT + r"\b"
)
FORGOT_REF = re.compile(
    r"\b(?:reference|refrence|booking number)\b[^.?!]*\b(?:yaad nahi|nahi yaad|bhool\w*|nahi pata|nahi hai|don't remember|do not remember|forgot|not remember|nahi mil raha)\b"
    r"|\b(?:i )?(?:don't|do not|dont) remember\b"
    r"|\b(?:i )?(?:forgot|forget) (?:the |my )?(?:reference|booking number|it)\b"
    r"|\b(?:reference )?(?:yaad nahi|nahi yaad|bhool gaya|bhool gayi|bhool gaye)\b"
    r"|\bmere paas reference nahi\b"
    r"|\bname (?:and|aur) age se\b|\bnaam (?:and|aur) (?:age|umar) se\b"
)
VAGUE_OPENING = re.compile(
    r"^(?:(?:hello|hi|assalam o alaikum|salam|jee|ji)[, ]+)?(?:"
    r"mujhe kuch poochna hai|mujhe kuch poochna tha|kuch poochna hai|kuch poochna tha|"
    r"i have a question|i wanted to ask something|can i ask something|"
    r"mujhe madad chahiye|help chahiye|i need (?:some )?help|can you help me|"
    r"mujhe information chahiye|kuch kaam hai|baat karni hai|"
    r"i need some information|mujhe kuch maloom karna hai)(?: please)?$"
)
WANT_VISIT = re.compile(
    r"\b(?:doctor se milna hai|doctor ko dikhana hai|doctor ke paas jana hai|"
    r"checkup karwana hai|check up karwana hai|muaina karwana hai|"
    r"i (?:need|want|would like) to see (?:a |the )?doctor|"
    r"i (?:need|want) a check ?up|doctor se appointment chahiye)\b"
)
FEE_FOLLOWUP = re.compile(
    r"^(?:aur |and |to )?(?:fees?|charges?|kitni fees?|fees? kitni(?: hai)?)(?: hai| hain)?$"
)
# Clear action words route deterministically, even before the retrained
# model is installed; ML/LLM understanding handles everything fuzzier.
RESCHEDULE_REQUEST = re.compile(
    r"\b(?:reschedule|rebook|postpone)\b"
    r"|\b(?:move|change|shift|swap)\b[^.?!]*\b(?:appointment|booking|visit|time|date|day)\b"
    r"|\b(?:appointment|booking|time|date|din)\b[^.?!]*\b(?:badal\w*|tabdeel|aage kar|dusre din|dusra din)\b"
    r"|\btime badal\w*\b"
)
CANCEL_REQUEST = re.compile(
    r"\b(?:cancel|cansel|mansookh)\b[^.?!]*\b(?:appointment|booking|visit|slot|number)?\b"
    r"|\b(?:appointment|booking)\b[^.?!]*\b(?:cancel|khatam kar|mansookh)\b"
)
BOOK_REQUEST = re.compile(
    r"\b(?:book|make|schedule|reserve)\b[^.?!]*\b(?:appointment|booking|visit|slot|checkup)\b"
    r"|\bappointment\b[^.?!]*\b(?:leni|lena|chahiye|book kar|kar dein|kar do|laga dein)\b"
    r"|\bnumber laga dein\b"
)
NEGATED_ACTION = re.compile(
    r"\b(?:do not|don't|dont|never|not|nahi|nahin)\b[^.?!]*"
    r"\b(?:cancel|reschedule|book|change|move)\b"
    r"|\b(?:cancel|reschedule|book)\b[^.?!]*\b(?:nahi|nahin|mat)\b"
)


def _visit_start(a):
    start = a["starts"]
    return start if isinstance(start, datetime) else datetime.fromisoformat(str(start))


def _serialise_visit(a):
    out = {}
    for key, value in a.items():
        out[key] = value.isoformat() if hasattr(value, "isoformat") else value
    return out


def present_visit(db, call, a):
    """Read back a verified visit exactly as stored, then offer next steps."""
    s = call["state"]
    start = _visit_start(a)
    status = a.get("status") or "Booked"
    can_change = start > now() and status in ("Booked", "Confirmed")
    s["checked"] = _serialise_visit(a)
    s["can_change"] = can_change
    s.pop("lookup_options", None)
    if s.get("action") in ("cancel", "reschedule") and can_change:
        s.update(
            visit_id=a["id"],
            patient=a["patient_id"],
            doctor=a["doctor_id"],
            doctor_name=a["doctor"],
            doctor_fee=a.get("doctor_fee"),
            name=a["name"],
            starts=start.isoformat(),
            expected=start.isoformat(),
        )
        if s["action"] == "cancel":
            return recap(s)
        s["step"] = "date"
        if s.get("day"):
            return offer(db, call, date.fromisoformat(s["day"]))
        return DATE
    s["step"] = "checked"
    call["intent"] = "check_appointment"
    fee = (
        f" The consultation fee is {a['doctor_fee']:,} rupees."
        if a.get("doctor_fee")
        else ""
    )
    specialty = f" ({a['specialty']})" if a.get("specialty") else ""
    reference = a.get("voice_reference") or a["id"]
    if can_change:
        lead = (
            f"I found it. {a['name']} has an appointment with Dr {a['doctor']}"
            f"{specialty} on {start:%A, %d %B %Y at %I:%M %p}, Pakistan time. "
            f"Status: {status}.{fee} Reference {reference}."
        )
        offer_text = (
            " Would you like to reschedule it, cancel it, or is there "
            "anything else I can help with?"
        )
    else:
        if status == "Cancelled":
            what = "was cancelled"
        elif status in ("Completed", "No-show"):
            what = f"is marked {status.lower()}"
        else:
            what = "has already passed"
        lead = (
            f"I found it. {a['name']}'s appointment with Dr {a['doctor']}"
            f"{specialty} was on {start:%A, %d %B %Y at %I:%M %p}, Pakistan "
            f"time, and it {what}.{fee} Reference {reference}."
        )
        offer_text = (
            " Would you like to book a new appointment, or is there "
            "anything else I can help with?"
        )
    if s.get("draft"):
        offer_text += " Or say continue booking to go back to your new booking."
    return lead + offer_text


def verify_failed(call):
    """Generic failure with real alternatives; never loop the same request."""
    s = call["state"]
    s["step"] = "verify_failed"
    call["intent"] = "verify_failed"
    return (
        "I couldn't verify that appointment, and no changes have been made. "
        "I can try again with the reference number, find it by patient name "
        "and age, save a message for staff, or book a new appointment. "
        "Which would you like?"
    )


def verify_visit(db, call):
    s = call["state"]
    a = one(
        db,
        """select a.id,a.patient_id,a.doctor_id,a.starts,a.status,a.voice_reference,
    a.age_at_booking,p.name,p.dob,p.reported_age,p.age_on,
    d.name doctor,d.fee doctor_fee,sp.name specialty from appointments a
    join doctors d on d.id=a.doctor_id join specialties sp on sp.id=d.specialty_id
    join patients p on p.id=a.patient_id
    where ((a.voice_reference is null and a.id=:ref and p.dob=:dob)
       or (a.voice_reference=:ref and lower(p.name)=lower(:patient_name)))""",
        ref=s["ref"],
        dob=s.get("dob"),
        patient_name=s.get("verify_name"),
    )
    if not a:
        return verify_failed(call)
    return present_visit(db, call, a)


def _age_matches(a, age):
    if a.get("age_at_booking") == age:
        return True
    today = now().date()
    dob = a.get("dob")
    if dob:
        if isinstance(dob, str):
            dob = date.fromisoformat(dob)
        years = today.year - dob.year - int((today.month, today.day) < (dob.month, dob.day))
        return years == age
    reported, age_on = a.get("reported_age"), a.get("age_on")
    if reported is None or not age_on:
        return False
    if isinstance(age_on, str):
        age_on = date.fromisoformat(age_on)
    elapsed = today.year - age_on.year
    months = (today - age_on).days
    difference = age - reported
    return max(0, elapsed - 1) <= difference <= min(elapsed + 1, (months + 364) // 365)


def find_by_name_age(db, call):
    """Name + age lookup for callers who do not remember their reference."""
    s = call["state"]
    found = rows(
        db,
        """select a.id,a.patient_id,a.doctor_id,a.starts,a.status,a.voice_reference,
    a.age_at_booking,p.name,p.dob,p.reported_age,p.age_on,
    d.name doctor,d.fee doctor_fee,sp.name specialty from appointments a
    join doctors d on d.id=a.doctor_id join specialties sp on sp.id=d.specialty_id
    join patients p on p.id=a.patient_id
    where lower(p.name)=lower(:patient_name) order by a.starts""",
        patient_name=s.get("verify_name"),
    )
    found = [a for a in found if _age_matches(a, s.get("age"))]
    if s.get("action") in ("cancel", "reschedule"):
        found = [
            a for a in found
            if _visit_start(a) > now() and a.get("status") in ("Booked", "Confirmed")
        ]
    else:
        upcoming = [a for a in found if _visit_start(a) > now()]
        past = [a for a in found if _visit_start(a) <= now()]
        found = upcoming + past[::-1]
    if not found:
        return verify_failed(call)
    if len(found) == 1:
        return present_visit(db, call, found[0])
    options = found[:3]
    s["lookup_options"] = [_serialise_visit(a) for a in options]
    s["step"] = "lookup_pick"
    call["intent"] = "check_appointment"
    labels = []
    for i, a in enumerate(options, 1):
        start = _visit_start(a)
        labels.append(
            f"{i}: Dr {a['doctor']} on {start:%A, %d %B at %I:%M %p} ({a.get('status') or 'Booked'})"
        )
    return (
        "I found more than one appointment for that name and age. "
        + ". ".join(labels)
        + ". Which one? You can say the number or the doctor's name."
    )


def start_existing(call, action, text=""):
    s = call["state"]
    draft = s.get("draft")
    day = parse_day(text) if action == "reschedule" else None
    s.clear()
    s.update(
        step="ref",
        action=action,
        day=day.isoformat() if day else None,
    )
    if draft:
        s["draft"] = draft
    remember_period(s, text)
    call["intent"] = {
        "check": "check_appointment",
        "cancel": "cancel_appointment",
        "reschedule": "reschedule_appointment",
    }[action]
    return PERSONAL["ref"]


def start_alternative(call, text=""):
    """Reference forgotten: find the visit by patient name and age instead."""
    s = call["state"]
    s["lookup"] = True
    s.pop("ref", None)
    s.pop("dob", None)
    name = None
    intro = re.search(
                r"\b(?:my name is|mera naam) (.+?)(?: hai|,| and | but |$)", text
            )
    if intro:
        name = patient_name(intro[1].strip())
    if not name and not FORGOT_REF.search(text):
        name = patient_name(text)
    if name:
        s["verify_name"] = name
        s["step"] = "lookup_age"
        return (
            f"No problem, I can find it by name and age. I have the name as "
            f"{name}. How old is the patient?"
        )
    s.pop("verify_name", None)
    s["step"] = "lookup_name"
    return (
        "No problem at all. I can find it by patient name and age instead. "
        "What full name was used for this appointment?"
    )


def menu_reply(call, lead="Of course. "):
    call["state"]["step"] = "menu"
    call["intent"] = "menu"
    return lead + MENU


def _restore_draft(call):
    s = call["state"]
    draft = s.pop("draft", None)
    if not draft:
        return None
    s.clear()
    s.update(draft)
    return resume_draft(call)


def handle_menu(db, call, text):
    s = call["state"]
    if re.search(r"\b(?:staff|human|operator|message)\b", text):
        s.pop("step", None)
        return staff_message(call)
    if CHECK_REQUEST.search(text) or re.fullmatch(
        r"(?:two|2|second|doosra|dusra|check|check appointment|existing appointment|previous appointment)(?: please)?",
        text,
    ):
        return start_existing(call, "check", text)
    if re.search(r"\b(?:reschedule|move|change|shift|badal)\b", text) or re.fullmatch(
        r"(?:three|3|third|teesra)(?: please)?", text
    ):
        return start_existing(call, "reschedule", text)
    if re.search(r"\b(?:cancel|delete|call off)\b", text) or re.fullmatch(
        r"(?:four|4|fourth|chautha)(?: please)?", text
    ):
        return start_existing(call, "cancel", text)
    if re.fullmatch(
        r"(?:five|5|fifth|panchwan|fees?|timings?|fees and timings|clinic timings)(?: please)?",
        text,
    ) or FEE_FOLLOWUP.match(text):
        hours = faq(db, HOURS) or ""
        s.update(step="details", purpose="consultation_fees")
        return (
            (hours + " " if hours else "")
            + "For fees, which department or doctor are you asking about?"
        )
    if re.search(r"\b(?:book|new appointment|appointment leni|appointment lena)\b", text) or re.fullmatch(
        r"(?:one|1|first|pehla)(?: please)?", text
    ):
        s.clear()
        s.update(action="book", step="concern")
        remember_period(s, text)
        return choose_doctor(db, call, find_doctors(db, text), parse_day(text), text)
    if text in {"no", "no thanks", "nothing", "that's all", "thanks", "thank you"}:
        s.clear()
        call["outcome"] = "Ended"
        return "Thank you for calling MediCare. Goodbye."
    return "Sorry, I didn't catch that. " + MENU


COMPLAINT = re.compile(
    r"\b(?:complaint|complain|shikayat|bad service|poor service|very bad|"
    r"unacceptable|rude|misbehav\w*|badtameezi|waiting (?:too long|for hours)|"
    r"bohat dair|bohat der|ghanta wait|nobody (?:cares|listens)|"
    r"worst|disappointed|naraz|gussa|angry|furious|fed up|tang aa)\b"
)


def handle_complaint_offer(db, call, text):
    s = call["state"]
    if re.search(r"\b(?:message|staff|human|operator|yes|haan|please)\b", text):
        s.pop("step", None)
        return staff_message(call)
    if re.search(r"\b(?:book|appointment|check|reschedule|cancel|fees?|timings?)\b", text):
        return menu_reply(call, "Of course. ")
    if text in {"no", "no thanks", "nothing", "that's all", "thanks", "thank you"}:
        s.clear()
        return "Thank you for telling me. Is there anything else I can help with?"
    # Anything else is the complaint itself: save it for staff review.
    call.update(message=text, outcome="Message recorded", escalated=True)
    s.clear()
    return (
        "Thank you, I have saved that for the clinic staff to review. "
        "I am sorry again for the trouble. Is there anything else I can help with?"
    )


def handle_checked(db, call, text):
    s = call["state"]
    if s.get("draft") and re.search(
        r"\b(?:continue|resume|back to|go back)\b.*\b(?:booking|appointment|new)\b|\bcontinue booking\b",
        text,
    ):
        return _restore_draft(call)
    if re.search(r"\b(?:staff|human|operator|message)\b", text):
        return staff_message(call)
    if CHECK_REQUEST.search(text) or re.search(
        r"\b(?:check again|dusri appointment check|another appointment check)\b", text
    ):
        return start_existing(call, "check", text)
    if s.get("can_change") and re.search(
        r"\b(?:reschedule|move|change|shift|badal|dusre din|another day)\b", text
    ):
        s["action"] = "reschedule"
        day = parse_day(text)
        s["day"] = day.isoformat() if day else None
        remember_period(s, text)
        return present_visit(db, call, s["checked"])
    if s.get("can_change") and re.search(r"\b(?:cancel|delete|call off)\b", text):
        s["action"] = "cancel"
        return present_visit(db, call, s["checked"])
    if FEE_FOLLOWUP.match(text) or re.search(r"\b(?:fees?|cost|charge)\b", text):
        fee = (s.get("checked") or {}).get("doctor_fee")
        if fee:
            return f"The consultation fee is {fee:,} rupees. Anything else I can help with?"
    if re.search(r"\b(?:book|new appointment|nayi appointment|another appointment)\b", text):
        draft = s.get("draft")
        s.clear()
        s.update(action="book", step="concern")
        if draft:
            s["draft"] = draft
        return choose_doctor(db, call, find_doctors(db, text), parse_day(text), text)
    if text in {
        "no", "no thanks", "no thank you", "nothing", "nothing else",
        "that's all", "thanks", "thank you", "okay", "ok", "theek hai",
    }:
        if s.get("draft"):
            return _restore_draft(call)
        s.clear()
        return "You're welcome. Is there anything else I can help with?"
    return (
        "Would you like to reschedule it, cancel it, book a new appointment, "
        "or is there something else?"
        if s.get("can_change")
        else "Would you like to book a new appointment, or is there something else?"
    )


def handle_verify_failed(db, call, text):
    s = call["state"]
    if re.search(r"\b(?:staff|human|operator|message)\b", text):
        return staff_message(call)
    if re.search(r"\b(?:name|naam|age|umar|find|dhoond|dhund)\b", text):
        return start_alternative(call, text)
    if re.search(r"\b(?:reference|try again|dobara|again)\b", text):
        s["step"] = "ref"
        s.pop("lookup", None)
        return PERSONAL["ref"]
    if re.search(r"\b(?:book|new appointment|nayi appointment)\b", text):
        s.clear()
        s.update(action="book", step="concern")
        return choose_doctor(db, call, find_doctors(db, text), parse_day(text), text)
    if s.get("draft") and re.search(r"\b(?:continue|resume|back)\b", text):
        return _restore_draft(call)
    return menu_reply(call, "No problem. ")


def commit_request(db, s, call):
    try:
        with db.begin_nested():
            if s["action"] == "book":
                p = save_patient(db, s)
                a = reserve(
                    db,
                    s["doctor"],
                    p["id"],
                    datetime.fromisoformat(s["starts"]),
                    "AI " + call["channel"].lower(),
                    uuid4(),
                    call["id"],
                    reason=s.get("visit_reason"),
                    age=s["age"],
                )
            else:
                cancel = s["action"] == "cancel"
                a = change(
                    db,
                    s["visit_id"],
                    "Cancelled" if cancel else None,
                    None if cancel else datetime.fromisoformat(s["starts"]),
                    expected=datetime.fromisoformat(s["expected"]),
                )
    except (HTTPException, IntegrityError):
        if call["batch"].get("booked"):
            call["outcome"] = "Booked"
            return "I couldn't complete this visit. Your previous bookings are unchanged. Please ask staff for help with this one."
        call["outcome"] = "Change declined"
        return "I couldn't complete that request. No changes made. Please try another slot or contact staff."
    if s["action"] == "book":
        return after_booking(db, call, a)
    word = {"cancel": "Cancelled", "reschedule": "Rescheduled"}[s["action"]]
    call["outcome"] = word
    return f"{word}. Your appointment reference is {a.get('voice_reference') or a['id']}. Please keep it. Thank you for calling MediCare."


def urgent(call):
    call.update(outcome="Emergency advice", escalated=True)
    number = f" on {settings.emergency_number}" if settings.emergency_number else ""
    return (
        "Contact local emergency services"
        + number
        + " immediately or go to the nearest emergency department now. Do not wait for this clinic. I cannot dispatch help."
    )


MEDICAL_REPLY = (
    "I understand you are looking for guidance, but I cannot diagnose or "
    "suggest medicine. A doctor can examine you properly. Would you like "
    "me to check appointment times, or save a message for staff?"
)


def medical_question(text):
    return re.search(
        r"diagnos|(?<!general )medicine|prescri|treatment|should i take|medical advice|dosage|antibiotic|"
        r"what (?:disease|illness|condition|do i have|should i do|are the symptoms)|do i have\b|how (?:do i|to) (?:treat|cure)",
        text,
    )


def contact_request(text):
    if re.search(
        r"\b(?:my|his|her|our|patient's|same|that) (?:phone |mobile )?number\b", text
    ) or (re.search(r"\b(?:phone|mobile) number", text) and digits(text)):
        return False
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
    "ref": "Please give your booking reference. If you don't remember it, just say so and I will find it by name and age.",
    "lookup_name": "What full name was used for this appointment?",
    "lookup_age": "How old is the patient?",
    "lookup_pick": "Which appointment? You can say the number or the doctor's name.",
    "checked": "Would you like to reschedule it, cancel it, or is there anything else?",
    "menu": "Which one would you like: book, check, reschedule, cancel, or fees and timings?",
    "verify_failed": "Would you like to try the reference again, find it by name and age, speak to staff, or book a new appointment?",
    "name": "What's the patient's name?",
    "phone": "And what's the best mobile number? You can say it in parts, starting with zero three.",
    "age": "How old is the patient?",
    "verify_name": "What full name was used for this appointment?",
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
    if topic == "repeat" and step == "confirm" and call["state"].get("starts"):
        return recap(call["state"])
    if topic == "repeat":
        # Only repeat the receptionist's previous words, never run the previous turn again.
        if last.get("role") == "AI" and last.get("text") and step not in PERSONAL:
            return last["text"]
        return resume_line
    if topic == "audio_issue":
        return "Sorry about that. I'll keep it short. " + resume_line
    if topic == "identity":
        return "I'm the virtual receptionist at MediCare Multispecialty Clinic. I can check openings, book visits and answer questions about the clinic."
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
    return (
        response if topic in {"wellbeing", "thanks"} else response + " " + resume_line
    )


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
        or (
            TIME.search(text)
            and re.search(r"\b(?:come|at|around|about|do|work|take)\b|\d:\d", text)
        )
        or FLEXIBLE.search(text)
        or re.search(
            r"\b(?:morning|afternoon|evening|first|second|third|fourth|\d{1,2}(?::\d\d)?\s*[ap]\.?m)\b",
            text,
        )
    )


def provider_question(db, call, text):
    """Look up active clinicians and real openings without losing a pending request."""
    s = call["state"]
    step = s.get("step")
    if re.search(
        r"\b(?:cancel|reschedule|don't|not|no longer|payment|book and)\b", text
    ):
        return None
    named = re.search(r"\b(?:dr|doctor)\.?\s+([a-z]+)", text)
    if named and named[1] in {
        "available",
        "you",
        "they",
        "there",
        "here",
        "has",
        "does",
        "will",
        "that",
        "would",
        "can",
        "could",
        "count",
        "i",
        "name",
        "names",
        "list",
        "at",
        "was",
        "should",
        "free",
        "open",
        "ki", "ka", "ke", "ko", "hai", "hain", "fees", "fee",
        "kitni", "kitne", "kitna", "sahab", "wala", "wali",
        "for",
        "on",
        "in",
        "with",
        "today",
        "tomorrow",
        "who",
        "is",
        "do",
        "please",
    }:
        named = None
    match = departments(text)
    ask_times = bool(
        re.search(
            r"\b(?:available|availability|openings?|free slots?|when can i see|do you have|is there|does .* work|any slots?|on duty|دستیاب)\b",
            text,
        )
    )
    route = call.get("route")
    fee = bool(re.search(r"\b(?:fees?|cost|price|charge[sd]?|how much)\b", text))
    details = bool(
        re.search(
            r"\b(?:who is|qualifications?|experience|tell me about|specializes?|profile)\b",
            text,
        )
    )
    context = bool(
        re.search(r"\b(?:he|she|they|that doctor|the doctor|him|her)\b", text)
        and (s.get("last_doctor") or s.get("doctor"))
    )
    if re.search(r"\b(?:qualifications?|experience|profile)\b", text) and (
        s.get("last_doctor") or s.get("doctor") or s.get("candidates")
    ):
        context = True
    if not (match or named or context or route == "doctor_availability"):
        return None
    if not (
        ask_times
        or named
        or (details and match)
        or context
        or route == "doctor_availability"
    ):
        return None
    docs = contextual_doctors(db, s, text)
    if named:
        docs = [d for d in active_doctors(db) if named[1] in d["name"].lower().split()]
        if not docs:
            return "I can't find that name in our active doctor list. Could you spell the last name or tell me the department?"
    if not docs:
        if ask_times and match:
            return "I don't see an active clinician in that department. Would you like to leave a message for staff?"
        return None
    if (
        named
        and re.fullmatch(
            r"(?:any |is there (?:a )?|do you have (?:a )?)?(?:dr|doctor)\.? (?:[a-z]+ ){0,2}[a-z]+",
            text,
        )
        and not ask_times
    ):
        details = True
    if fee or details:
        if not call.get("route") and classify(call, text) == "emergency":
            return urgent(call)
        intent = "consultation_fees" if fee else "doctor_information"
        call["intent"] = intent
        return resume(call, doctor_info(s, docs, intent))
    if not ask_times and route != "doctor_availability":
        return None
    call["intent"] = "doctor_availability"
    day = parse_day(text)
    if step not in {None, "concern", "date", "doctor"}:
        # Availability as an aside does not replace an already selected slot or patient.
        scratch = {"state": {"action": "book", "step": "concern"}}
        remember_period(scratch["state"], text)
        scratch["state"]["flexible"] = True
        choose_doctor(db, scratch, docs, day, text)
        return scratch.get("facts") or "I couldn't verify an opening for that request."
    if not step:
        s.clear()
        s.update(action="book", step="concern")
    remember_period(s, text)
    if not day and s.get("day"):
        day = date.fromisoformat(s["day"])
    s["flexible"] = True
    return choose_doctor(db, call, docs, day, text)


def respond(db, call, raw):
    # Keep a queue of requested visits separate from the current patient's details.
    s = call["state"]
    batch = call["batch"] = s.pop("_batch", {})
    try:
        call.pop("phone_input", None)
        call.pop("readback", None)
        call.pop("caller_prompt", None)
        starting = not s.get("step")
        reply = _respond(db, call, raw)
        if (
            starting
            and s.get("action") == "book"
            and not batch.get("total")
            and not s.get("name")
        ):
            volunteered = re.search(
                r"\bmy (?:full )?name is (.+?)(?=,|\.|\band\b|\bi (?:need|want|would|have)|$)",
                raw,
                re.IGNORECASE,
            )
            if volunteered and (name := patient_name(volunteered[1].strip().lower())):
                s["name"] = name
        if s.get("phone") and s.get("step") == "confirm":
            number = read_number(s["phone"][-4:]) if s.get("from_line") else read_number(local_number(s["phone"]))
            if number in reply:
                call["readback"] = reply.replace(number, "[number read back]")
        if call.get("outcome") == "Ended" and batch.get("booked"):
            call["outcome"] = "Booked"
        return reply
    finally:
        if batch and call.get("outcome", "In progress") == "In progress":
            s["_batch"] = batch
        call.pop("batch", None)


def resume_draft(call):
    s = call["state"]
    step = s["step"] = s.pop("before_message", s["step"])
    call["intent"] = "resume"
    if step == "confirm" and s.get("starts"):
        return recap(s)
    if step == "concern":
        return "What brings you in?"
    if step == "phone" and s.get("action") == "book":
        if partial := s.get("phone_buffer"):
            return f"I have {len(partial)} digits so far. Go ahead with the rest of the mobile number."
        if question := offer_line(call):
            return question
        if s.get("name"):
            return f"I have the name as {s['name']}. What's the best mobile number for this visit?"
    if step == "slot" and s.get("choices"):
        s.pop("slot_misses", None)
        if s.get("slot_summary"):
            summary = s["slot_summary"]
            return summary if summary.endswith("?") else summary + " Which works?"
        options = [datetime.fromisoformat(value) for value in s["choices"][:3]]
        times = ", ".join(value.strftime("%I:%M %p") for value in options)
        return f"We were choosing a time on {options[0]:%A, %d %B}. I offered {times}. Which works for you?"
    return RESUME.get(step, "What would you like to pick up again?")


def _respond(db, call, raw):
    for key in (
        "intent",
        "prediction",
        "facts",
        "goal",
        "casual",
        "check_audio",
        "social",
        "composed",
        "llm_slots",
    ):
        call.pop(key, None)
    s = call["state"]
    step = s.get("step")
    if emergency(raw) or call.get("route") == "emergency":
        return urgent(call)
    original = raw
    raw = normalize(raw, step)
    text = raw.lower().strip(" .!?,")
    if (
        step == "confirm"
        and original.endswith(("?", "؟"))
        and text
        in {
            "yes",
            "haan",
            "confirm",
            "yes please",
            "yes confirm",
            "yes i confirm",
            "i confirm",
            "ji haan",
        }
    ):
        return PERSONAL["confirm"]
    batch = call["batch"]
    if re.fullmatch(
        r"(?:please )?(?:end|disconnect|close|hang up)(?: (?:this |the )?call)?(?: please)?|(?:thank you|thanks)[, ]+(?:bye|goodbye|that's all)|(?:that'?s all|goodbye|bye|allah hafiz)",
        text,
    ) or (
        not step
        and batch.get("booked")
        and text
        in {"no", "no thanks", "no thank you", "nothing else", "thanks", "thank you"}
    ):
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
    decision = line_choice(call, text, original.endswith(("?", "؟")))
    if decision:
        call["intent"] = "contact_choice"
        if decision == "manual":
            return "Sure. What mobile number should I use instead?"
        if decision == "missing":
            return "I can't see a calling number here. What's the best mobile number?"
        if decision == "ask":
            return offer_line(call, requested=True)
        return after_contact(call)
    if call.get("route") == "menu" and not step:
        return menu_reply(call)
    if step == "menu":
        return handle_menu(db, call, text)
    if step == "complaint_offer":
        return handle_complaint_offer(db, call, text)
    if call.get("route") == "complaint" or COMPLAINT.search(text):
        call["intent"] = "complaint"
        apology = (
            "I am really sorry about that. That is not the experience we "
            "want for you. "
        )
        if step:
            return resume(call, apology.strip())
        s["step"] = "complaint_offer"
        return apology + (
            "Would you like me to save a message for the clinic staff about "
            "this, or shall I help you with an appointment?"
        )
    if step == "checked":
        return handle_checked(db, call, text)
    if step == "verify_failed":
        return handle_verify_failed(db, call, text)
    if (
        step == "confirm"
        and s.get("action") in ("book", "reschedule")
        and re.search(r"\b(?:nahi|nahin|not|instead|change|badal)\b", text)
        and (corrected_day := parse_day(text))
    ):
        for key in ("starts", "choices", "choice_doctors", "schedules",
                    "slot_summary", "shown"):
            s.pop(key, None)
        remember_period(s, text)
        call["intent"] = "correct_day"
        return offer(db, call, corrected_day)
    if (
        step == "confirm"
        and s.get("action") == "book"
        and text in {"no", "not correct", "that's wrong", "that is wrong"}
    ):
        return "I haven't booked it. What should I change? You can correct the name, number, age or time, or say stop."
    if text in (
        "no",
        "no thanks",
        "stop",
        "start over",
        "never mind",
        "cancel request",
        "cancel this request",
    ):
        clear_group(batch)
        s.clear()
        if batch.get("booked"):
            return "I've stopped this request. Your earlier confirmed bookings are unchanged."
        return "I stopped that request. How else may I help?"
    if answer := draft_question(call, text):
        return answer
    if wants_to_resume(original, s):
        return resume_draft(call)
    if s.get("action") in ("check", "cancel", "reschedule") and step in (
        "ref", "verify_name", "dob", "lookup_name", "lookup_age",
    ):
        if FORGOT_REF.search(text) or FORGOT_REF.search(original.lower()):
            return start_alternative(call, text)
        if step == "ref" and not digits(text) and not QUESTION.search(text):
            # Caller gave a name instead of a reference: use it, do not loop.
            if patient_name(text):
                return start_alternative(call, text)
    if (
        step != "confirm"
        and CHECK_REQUEST.search(text)
        and not re.search(
            r"\b(?:cancel|reschedule|book a new|new appointment)\b", text
        )
    ):
        if step and s.get("action") == "book":
            draft = {k: v for k, v in s.items() if k != "draft"}
            s.clear()
            s["draft"] = draft
        return start_existing(call, "check", text)
    if not NEGATED_ACTION.search(text) and step not in (
        "ref", "verify_name", "dob", "lookup_name", "lookup_age", "lookup_pick",
    ):
        existing_action = None
        if re.search(r"\b(?:how do i|how to|policy|procedure)\b", text):
            existing_action = None
        elif RESCHEDULE_REQUEST.search(text):
            existing_action = "reschedule"
        elif CANCEL_REQUEST.search(text):
            existing_action = "cancel"
        if existing_action and s.get("action") != existing_action:
            if step and s.get("action") == "book":
                draft = {k: v for k, v in s.items() if k != "draft"}
                s.clear()
                s["draft"] = draft
            return start_existing(call, existing_action, text)
        if (
            not step
            and BOOK_REQUEST.search(text)
            and not re.search(
                r"\b(?:two|three|four|both|do|teen|char|dono|bachon|children|kids)\b",
                text,
            )
        ):
            s.clear()
            s.update(action="book", step="concern")
            remember_period(s, text)
            call["intent"] = "book_appointment"
            return choose_doctor(
                db, call, find_doctors(db, text), parse_day(text), text
            )
    if not step and VAGUE_OPENING.match(text):
        return menu_reply(call)
    if not step and WANT_VISIT.search(text):
        s.clear()
        s.update(action="book", step="concern")
        remember_period(s, text)
        call["intent"] = "book_appointment"
        return choose_doctor(db, call, find_doctors(db, text), parse_day(text), text)
    if FEE_FOLLOWUP.match(text):
        doctor_id = s.get("doctor") or s.get("last_doctor")
        docs = (
            [d for d in active_doctors(db) if d["id"] == doctor_id]
            if doctor_id else []
        )
        if docs:
            answer = doctor_info(s, docs, "consultation_fees")
            return resume(call, answer) if step else answer + " Anything else I can help with?"
        if not step:
            s.update(step="details", purpose="consultation_fees")
            return prompt(call, "concern")
    if not step and re.fullmatch(
        r"(?:aur )?(?:kal|tomorrow|shaam ko|evening mein|subah ko|morning mein)"
        r"(?: ho sakta hai| ho sakti hai| milega| milegi| available hai)?",
        text,
    ):
        s.clear()
        s.update(action="book", step="concern")
        if "kal" in text or "tomorrow" in text:
            s["day"] = (now().date() + timedelta(days=1)).isoformat()
        if "shaam" in text or "evening" in text:
            s["period"] = "evening"
        if "subah" in text or "morning" in text:
            s["period"] = "morning"
        call["intent"] = "book_appointment"
        return prompt(call, "concern")
    if re.fullmatch(
        r"(?:koi )?(?:dusra|doosra|another|different|other) doctor(?: hai| milega)?",
        text,
    ):
        if step in ("slot", "date", "concern") and s.get("doctor"):
            docs = [
                d for d in active_doctors(db)
                if d["id"] != s["doctor"]
                and d.get("specialty") == s.get("doctor_specialty", d.get("specialty"))
            ]
            current = [d for d in active_doctors(db) if d["id"] == s["doctor"]]
            if current:
                docs = [
                    d for d in active_doctors(db)
                    if d["id"] != s["doctor"]
                    and d.get("specialty") == current[0].get("specialty")
                ]
            if docs:
                for key in ("schedules", "choices", "choice_doctors", "shown",
                            "slot_summary", "starts"):
                    s.pop(key, None)
                day = date.fromisoformat(s["day"]) if s.get("day") else None
                return choose_doctor(db, call, docs, day, text)
            return resume(
                call,
                "There is only one active doctor in that department right now.",
            ) if step else "Which department are you asking about?"
        if not step:
            return "Which department or specialty are you asking about?"

    plan, answer = call.get("plan") or (None, "")
    if step != "message" and not (
        medical_question(text) or call.get("route") == "medical_question"
    ):
        if response := roster_question(db, call, text, parse_day(text)):
            return response
        if (
            step not in PERSONAL
            and (
                text
                in {
                    "sorry",
                    "pardon",
                    "pardon me",
                    "come again",
                    "say again",
                    "sorry what",
                }
                or plan == "repeat"
            )
            and history
        ):
            return aside(call, "repeat", step)
        last_intent = history[-2].get("intent") if len(history) > 1 else None
        if (
            history
            and last_intent not in {"only", "alternative", "recommend", "repeat"}
            and s.get("roster")
        ):
            s["roster"].pop("staff_offer", None)
            s["roster"].pop("suggested", None)
        if (s.get("roster") or {}).get("staff_offer") and text in {
            "yes",
            "please",
            "yes please",
            "sure",
            "okay",
            "ok",
        }:
            return staff_message(call)
        if response := take_suggestion(db, call, text, parse_day(text)):
            return response
    if control := controls(call, text):
        return control
    if medical_question(text) or call.get("route") == "medical_question":
        call["intent"] = "medical_question"
        return resume(call, MEDICAL_REPLY) if step else MEDICAL_REPLY
    if not step and re.search(
        r"\b(?:pain|hurts?|aching|dard|takleef|fever|bukhar|cough|khansi|rash|itch|"
        r"swelling|soojan|vomiting|ulti|dizzy|chakkar|weakness|kamzori)\b",
        text,
    ) and departments(text):
        # Symptom described: empathy, right department, offer times.
        # Never a diagnosis or medicine suggestion.
        matches = find_doctors(db, text)
        if matches:
            s.clear()
            s.update(step="visit", suggestions=[m["id"] for m in matches])
            remember_period(s, text)
            day = parse_day(text)
            if day:
                s["day"] = day.isoformat()
            dept = matches[0]["specialty"]
            call["intent"] = "symptom_routing"
            return (
                f"I am sorry to hear that. That sounds like something our "
                f"{dept} doctors should look at. Would you like me to check "
                f"the earliest appointment times?"
            )
    if s.get("action") == "book" and step in {"age", "confirm"}:
        if (
            SUFFIX.search(text)
            or prefix_edit(text)
            or (
                len(digits(text)) >= 11
                and digits(text).startswith(("03", "92", "0092"))
            )
            or (
                PHONE_CHANGE.search(text)
                and (
                    len(digits(text)) >= 3
                    or re.search(r"\b(?:phone|mobile|number|digits)\b", text)
                )
            )
        ) and not contact_request(text):
            s["step"] = "phone"
            if digits(text) or SUFFIX.search(text):
                return continue_step(db, call, text)
            return "Of course. What should the mobile number be?"
        if step == "confirm" and (age := age_years(text)) is not None:
            s["age"] = age
            return recap(s)
    if (
        s.get("action") == "book"
        and step in {"phone", "age", "confirm"}
        and NAME_INTRO.match(text.replace("’", "'"))
    ):
        name = patient_name(text)
        if not name:
            return "What name should I use?"
        s["name"] = name
        call["intent"] = "correct_name"
        if step == "confirm":
            return recap(s)
        return "I have the name as " + name + ". " + PERSONAL[step]
    if (
        step in {"phone", "age", "confirm"}
        and s.get("action") == "book"
        and re.fullmatch(
            r"(?:i want (?:to (?:choose|pick) )?)?(?:another|a different) (?:day|time|slot)",
            text,
        )
    ):
        call["intent"] = "change_time"
        for key in (
            "starts",
            "choices",
            "day",
            "minute",
            "period",
        ):
            s.pop(key, None)
        s["step"] = "date"
        return prompt(call, "date")
    if re.fullmatch(
        r"(?:what|which) planet (?:are (?:you|we) (?:on|from)|do you live on)|where (?:is|are) (?:you|your planet)(?: from)?",
        text,
    ):
        call["intent"] = "identity"
        call["casual"] = "chat"
        return "I'm a virtual receptionist for MediCare here on Earth. " + RESUME.get(
            step, "I can help with clinic questions."
        )
    previous_topic = history[-2].get("intent") if len(history) >= 2 else None
    topic = social_topic(text)
    if (
        step != "message"
        and (step or call.get("hands_free") or not topic)
        and (chat := topic_for(text, previous_topic))
    ):
        call.update(social=chat, intent=chat, casual="chat")
        return TOPICS[chat].fallback
    if topic and (
        step or topic in {"connection", "audio_issue", "pause", "repeat", "identity"}
    ):
        if not step:
            classify(call, text)
        return aside(call, topic, step)
    if step == "message":
        call.update(message=original, outcome="Message recorded", escalated=True)
        return "Your message is saved for staff review. I have not transferred the call. Goodbye."
    # Explicit clinic inquiries can interrupt any step, including identity
    # collection. Only the observed caller's answer can move the booking on.
    inquiry = clinic_topic(text)
    if not inquiry and call.get("route") == "clinic_overview":
        inquiry = "clinic_overview"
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
        answer = clinic_answer(db, inquiry, more=more)
        return resume(call, answer) if step else answer
    if re.fullmatch(
        r"(?:who|which|what) (?:are |is )?(?:the |your )?(?:doctors?|clinicians?)(?: are| is| do you have)? (?:available|free|on duty)(?: right now| now| today)?",
        text,
    ):
        call["intent"] = "doctor_availability"
        return clinic_openings(db)
    if (
        plan == "resume"
        and s.get("action") == "book"
        and step
        and not re.search(r"\b(?:not|never|no|cancel|instead|don't)\b", text)
    ):
        return resume_draft(call)
    if service := service_question(db, text, plan):
        call["intent"] = "services"
        return resume(call, service) if step else service
    if (
        plan == "chat"
        and answer
        and not (departments(text) or parse_day(text) or contact_request(text))
    ):
        call.update(intent="chat", composed=True)
        return answer
    if (
        not step
        and departments(text)
        and re.search(
            r"\b(?:i want to visit|i need to visit|i would like to visit|i want to come in)\b",
            text,
        )
        and not re.search(r"\b(?:not|never|don't|cancel|reschedule)\b", text)
    ):
        docs = find_doctors(db, text)
        if docs:
            s.clear()
            s.update(action="book", step="concern")
            call["intent"] = "book_appointment"
            return choose_doctor(db, call, docs, parse_day(text), text)
    if step == "date" and text in {
        "available",
        "any available",
        "what's available",
        "what is available",
        "any openings",
    }:
        remember_period(s, "next available")
        return offer(db, call, None, flexible=True)
    if (
        step == "slot"
        and s.get("schedules")
        and re.fullmatch(
            r"(?:(?:i'll take|i want|i prefer|with|book with|let's go with) )?(?:dr\.? |doctor )?[a-z]+(?: [a-z]+)?(?: please)?(?: at (?:noon|[0-9:]+(?: [ap]m)?))?",
            text,
        )
        and any(
            set(d["name"].lower().split()).intersection(text.split())
            for d in s["schedules"]
        )
        and not QUESTION.search(text)
        and not re.search(
            r"\b(?:fee|cost|qualifications?|experience|available|who|about)\b", text
        )
    ):
        return continue_step(db, call, text)
    if not requested_visits(text) and (result := provider_question(db, call, text)):
        return result
    if call.get("route") == "chat" and not (
        re.search(
            r"\b(?:book|cancel|appointment|reschedule|clinic|doctor|treatment|medicine|pain|age|number|staff|location|hours|service|fee|mobile|yes|no)\b",
            text,
        )
        or departments(text)
        or digits(text)
        or parse_day(text)
        or step in {"confirm", "message"}
    ):
        call.update(intent="chat", casual="chat")
        return "I'm here and listening. What would you like to talk about?"
    if batch.get("booked") and re.fullmatch(
        r"(?:please |can you )?(?:what(?:'s| is)(?: my| the)?|repeat(?: my| the)?|read back(?: my| the)?) (?:last |booking |appointment )*reference(?: number)?(?: please)?",
        text,
    ):
        call["intent"] = "repeat"
        return f"Your most recent booking reference on this call is {batch['last_reference']}."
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
    count = requested_visits(original.lower()) or requested_visits(text)
    if not step and count:
        call["intent"] = "book_appointment"
        return begin_group(db, call, text, parse_day(text), count)
    if (
        step
        and s.get("action") == "book"
        and (count or MORE.search(text))
        and not re.search(r"\b(?:not|cancel|instead|don't|do not)\b", text)
        and (
            count
            or re.search(r"\b(?:another|one more|also|next child|next patient)\b", text)
        )
    ):
        additional = count - 1 if count else 1
        left = batch.get("remaining", 1)
        new_left = max(left, additional + 1)
        batch.update(remaining=new_left, total=batch.get("total", 1) + new_left - left)
        return (
            "I can help with those one at a time. Let's finish this visit first. "
            + (recap(s) if step == "confirm" else RESUME[step])
        )
    if (
        not step
        and batch.get("booked")
        and MORE.search(text)
        and not re.search(r"\b(?:not|cancel|don't|do not|never)\b", text)
    ):
        call["intent"] = "book_appointment"
        s.update(action="book", step="concern")
        remember_period(s, text)
        return choose_doctor(db, call, find_doctors(db, text), parse_day(text), text)
    if step in {"phone", "confirm", "age"} and re.fullmatch(
        r"(?:what|which|repeat|read back|can you repeat|tell me)(?: is)? (?:my |the )?(?:phone |mobile )?number(?: did you (?:get|hear))?",
        text,
    ):
        value = s.get("phone_buffer") or (
            local_number(s["phone"]) if s.get("phone") else ""
        )
        if value:
            call["readback"] = "[Mobile number read back]"
            if s.get("from_line") and not s.get("phone_buffer"):
                return f"You chose the calling number ending in {read_number(value[-4:])}."
            return (
                "I have "
                + read_number(value)
                + ". "
                + ("Go ahead with the rest." if step == "phone" else PERSONAL[step])
            )
        return PERSONAL["phone"]
    if (
        step == "slot"
        and spoken_choice(text, s["choices"])
        and not re.search(
            r"\b(?:fee|cost|charge|cancel|reschedule|where|doctor|dr|why|price|how much|phone)\b",
            text,
        )
    ):
        return continue_step(db, call, text)
    if (
        step == "phone"
        and TIME_REQUEST.search(text)
        and re.search(r"\b(?:before|after|at)\b|:\d\d", text)
        and not re.search(r"\b(?:number|digits|mobile|phone)\b", text)
    ):
        return "I kept your details. Say another time to change the appointment time."
    if step == "phone" and re.fullmatch(
        r"(?:sorry|oh sorry|wait|hang on|one moment|just a second)", text
    ):
        if "sorry" in text:
            s["phone_restart"] = True
            return "No problem. Go ahead with the correction."
        return "Take your time. I still have what you gave me."
    if (
        step == "phone"
        and not contact_request(text)
        and (
            not QUESTION.search(text)
            or prefix_edit(text)
            or SUFFIX.search(text)
            or re.search(r"\b(?:digits?|number|mobile)\b", text)
        )
        and not re.search(
            r"\b(?:fee|cost|hours|available|opening|doctor|cancel|reschedule)\b", text
        )
        and (
            digits(text)
            or "same number" in text
            or "same phone" in text
            or "same mobile" in text
        )
    ):
        return continue_step(db, call, text)
    if (
        step in {"age", "phone", "name", "verify_name", "ref", "dob",
                 "lookup_name", "lookup_age", "lookup_pick"}
        and call.get("route") == "continue"
        and not (QUESTION.search(text) or INTERRUPTION.search(text))
    ):
        return continue_step(db, call, text)
    if (
        step in {"date", "slot"}
        and s.get("action") == "book"
        and departments(text) - {"general medicine"}
        and not QUESTION.search(text)
        and not parse_day(text)
        and not spoken_choice(text, s.get("choices") or [])
    ):
        # Caller states the real concern after a general doctor was assumed:
        # switch department, keep everything already collected.
        docs = find_doctors(db, text)
        if docs and docs[0]["id"] != s.get("doctor"):
            day = date.fromisoformat(s["day"]) if s.get("day") else None
            for key in ("schedules", "choices", "choice_doctors", "shown",
                        "slot_summary", "starts"):
                s.pop(key, None)
            return choose_doctor(db, call, docs, day, text)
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
    # Count consecutive unclear turns so the caller gets concrete choices
    # instead of hearing the same clarifying question in a loop.
    if intent in {"clarify", "clarify_action", "other"} and not step:
        s["unclear"] = s.get("unclear", 0) + 1
    else:
        s.pop("unclear", None)
    if intent == "emergency":
        return urgent(call)
    if step and intent == "clarify_action" and not QUESTION.search(text):
        return "I still have the current request. You can continue, or say start over to change it."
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
        return staff_message(call)

    # Questions about a policy or the clinic must not start a personal workflow.
    info = information(db, call, text, intent)
    if info:
        if step and step != "details":
            return resume(call, info)
        if info.endswith("?"):
            return info
        return resume(call, info)
    if step:
        if (
            step in SCHEDULING
            and (QUESTION.search(text) or raw.endswith("?"))
            and intent not in OPERATIONS
        ):
            return "I couldn't match that to our clinic information. Are you asking about directions, hours or services?"
        if (
            intent == "book_appointment"
            and s.get("action") == "book"
            and not QUESTION.search(text)
        ):
            return resume_draft(call)
        if intent in OPERATIONS:
            return "I still have your current request. You can continue with it, or say start over."
        if intent == "wellbeing":
            return resume(call, "I'm doing well, thanks for asking!")
        return "I may have missed the question. Could you say it a different way?"
    if intent in ("other", "clarify", "clarify_action"):
        s.pop("unclear", None)
        return menu_reply(
            call, "Sorry, I want to make sure I help with the right thing. "
        )
    if intent in ("greeting", "wellbeing", "thanks"):
        return prompt(call, intent)
    if intent in ("check_appointment", "cancel_appointment", "reschedule_appointment"):
        return start_existing(call, OPERATIONS[intent], text)
    if intent in ("book_appointment", "doctor_availability"):
        slots = call.pop("llm_slots", {})
        day = parse_day(text) or (
            parse_day(slots["day"]) if slots.get("day") else None
        )
        doctors = contextual_doctors(db, s, text)
        if not doctors and slots.get("specialty"):
            doctors = find_doctors(db, slots["specialty"])
        s.clear()
        s.update(action="book", step="concern", day=day.isoformat() if day else None)
        remember_period(s, text)
        if slots.get("period") and not s.get("period"):
            s["period"] = slots["period"]
        return choose_doctor(db, call, doctors, day, text)
    if intent in ("consultation_fees", "doctor_information"):
        slots = call.pop("llm_slots", {})
        if slots.get("specialty"):
            docs = find_doctors(db, slots["specialty"])
            if docs:
                return resume(call, doctor_info(s, docs, intent))
        s.update(step="details", purpose=intent)
        return prompt(call, "concern")
    return prompt(call, "clarify")


def resume(call, facts):
    step = call["state"].get("step")
    if step in PERSONAL:
        # Answer the interruption, then return to the exact pending question
        # with everything already collected preserved.
        if step == "confirm" and call["state"].get("starts"):
            return facts + " Back to your booking. " + recap(call["state"])
        back = "booking" if call["state"].get("action") == "book" else "appointment"
        return facts + f" Back to your {back}. " + PERSONAL[step]
    if step == "visit":
        return facts + " Would you like me to check appointment times?"
    return prompt(
        call, "concern" if step in {"details", "doctor"} else step or "info", facts
    )


def contextual_doctors(db, s, text):
    doctors = find_doctors(db, text)
    previous = s.get("doctor") or s.get("last_doctor")
    if not doctors and s.get("step") == "slot" and len(s.get("choice_doctors", [])) > 1:
        return [d for d in active_doctors(db) if d["id"] in s["choice_doctors"]]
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
            ". ".join(f"Dr {d['name']} charges {d['fee']:,} rupees" for d in doctors)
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
        "check_appointment",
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
    if intent == "service_information" and re.fullmatch(
        r"(?:do you (?:provide|offer|have)|can i get) medical(?: care| services)?", text
    ):
        return "We offer medical consultations and diagnostic services. Which service are you looking for?"
    if intent == "service_information" and not re.search(
        r"\b(?:lab|laboratory|reports?|pharmacy)\b", text
    ):
        examples = [
            r["name"] for r in sorted(services, key=lambda r: len(r["name"]))[:3]
        ]
        if not examples:
            return (
                "I don't see a service list right now. I can take a message for staff."
            )
        return f"We list {len(services)} services, including {', '.join(examples)}. Which one are you interested in?"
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


def ask_contact(call):
    call["state"]["step"] = "phone"
    if question := offer_line(call):
        return question
    call["casual"] = "ask_phone"
    return PERSONAL["phone"]


def after_contact(call):
    s = call["state"]
    if "age" in s:
        return recap(s)
    s["step"] = "age"
    call["casual"] = "ask_age"
    return PERSONAL["age"]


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
        history = call.get("transcript", [])
        if history and history[-1].get("confirm_prompt") is False:
            return recap(s)
        return commit_request(db, s, call)
    if step == "ref":
        ref = digits(text)
        if not 1 <= len(ref) <= 9:
            misses = s["ref_misses"] = s.get("ref_misses", 0) + 1
            if misses >= 2:
                return start_alternative(call, text)
            return (
                "The reference is the number given when the appointment was "
                "booked. Please say it, or say I don't remember and I will "
                "find it by name and age."
            )
        s.pop("ref_misses", None)
        s["ref"] = int(ref)
        s["step"] = "verify_name" if s["ref"] >= 100000000 else "dob"
        return PERSONAL[s["step"]]
    if step == "phone":
        call["phone_input"] = True
        message = phone_entry(
            s,
            text,
            call["batch"].get("previous_phone") if s["action"] == "book" else None,
        )
        if not message or s.get("phone_buffer"):
            s.pop("offered_ending", None)
            s.pop("from_line", None)
        if message:
            if s.get("phone_buffer") and (
                read_number(s["phone_buffer"][:4]) in message
                or read_number(s["phone_buffer"][-4:]) in message
            ):
                call["readback"] = "[Partial mobile number read back]"
            return message
        return after_contact(call)
    if step == "verify_name":
        name = patient_name(text)
        if not name:
            misses = s["name_misses"] = s.get("name_misses", 0) + 1
            if misses >= 2:
                return verify_failed(call)
            return "Please say the patient's full name, as used when booking."
        s.pop("name_misses", None)
        s["verify_name"] = name
        return verify_visit(db, call)
    if step == "lookup_name":
        name = patient_name(text)
        if not name:
            misses = s["name_misses"] = s.get("name_misses", 0) + 1
            if misses >= 2:
                return verify_failed(call)
            return "Please say the patient's full name, as used when booking."
        s.pop("name_misses", None)
        s["verify_name"] = name
        s["step"] = "lookup_age"
        return PERSONAL["lookup_age"]
    if step == "lookup_age":
        years = age_years(text)
        if years is None:
            misses = s["age_misses"] = s.get("age_misses", 0) + 1
            if misses >= 2:
                return verify_failed(call)
            return "Just the patient's age in years, please. For example, twenty five."
        s.pop("age_misses", None)
        s["age"] = years
        return find_by_name_age(db, call)
    if step == "lookup_pick":
        options = s.get("lookup_options") or []
        chosen = None
        ordinal = re.search(
            r"\b(first|second|third|pehla|doosra|dusra|teesra|one|two|three|1|2|3)\b",
            text,
        )
        if ordinal:
            index = {
                "first": 0, "pehla": 0, "one": 0, "1": 0,
                "second": 1, "doosra": 1, "dusra": 1, "two": 1, "2": 1,
                "third": 2, "teesra": 2, "three": 2, "3": 2,
            }[ordinal[1]]
            if index < len(options):
                chosen = options[index]
        if not chosen:
            named = [
                a for a in options
                if set(a["doctor"].lower().split()) & set(text.split())
            ]
            if len(named) == 1:
                chosen = named[0]
        if not chosen:
            misses = s["pick_misses"] = s.get("pick_misses", 0) + 1
            if misses >= 2:
                return verify_failed(call)
            return PERSONAL["lookup_pick"]
        s.pop("pick_misses", None)
        return present_visit(db, call, chosen)
    if step == "age":
        years = age_years(text)
        if years is None:
            return "Just the patient's age in years, please. For example, twenty five."
        s["age"] = years
        return recap(s)
    if step == "dob":
        dob = parse_day(text, True)
        if not dob or not date(1900, 1, 1) <= dob <= now().date():
            misses = s["dob_misses"] = s.get("dob_misses", 0) + 1
            if misses >= 2:
                return start_alternative(call, text)
            return "Please give a valid birth date like 5 January 1999, or say I don't remember."
        s["dob"] = dob.isoformat()
        return verify_visit(db, call)
    if step == "name":
        if re.match(
            r"^(?:i think|i need|i want|do you|can i|one minute|not now|are you|hello|wait|i have|hold on|could i|could you|is there)\b",
            text,
        ):
            return "Take your time. What's the patient's name?"
        name, years = name_and_age(text)
        if not name:
            return PERSONAL["name"]
        s["name"] = name
        if years is not None:
            s["age"] = years
        return ask_contact(call)
    if step == "visit":
        if not re.search(
            r"\b(?:yes|okay|sure|please|book|appointment|haan|check (?:the )?(?:time|times|slots|availability))\b",
            text,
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
            if day.isoformat() != s["day"] or re.search(
                r"\b(?:morning|afternoon|evening)\b|\d{4}-", text
            ):
                return offer(db, call, day)
            if not TIME.search(text):
                return f"{day:%A} it is. Which time works?"
        if (
            s.get("schedules")
            and re.search(
                r"\b(?:none|neither|later|other times?|different times?|more options|anything else|another time)\b",
                text,
            )
            and not TIME.search(text)
        ):
            if summary := show_options(s, later=True):
                return prompt(call, "slot", summary)
            return "Those are the last openings that match. What other day works?"
        chosen = pick_slot(s, text)
        if s.pop("clarify_doctor", False):
            return s["slot_summary"]
        if (
            not chosen
            and re.search(r"\b(morning|afternoon|evening)\b", text)
            and s.get("day")
        ):
            return offer(db, call, date.fromisoformat(s["day"]))
        if (
            not chosen
            and "minute" in s
            and re.search(r"\b[ap]\.?\s*m\b|\d[ap]m\b", text)
        ):
            return offer(db, call, date.fromisoformat(s["day"]))
        if not chosen and TIME.search(text) and s.get("slot_summary"):
            return "I can’t match that time. " + s["slot_summary"]
        if not chosen:
            misses = s["slot_misses"] = s.get("slot_misses", 0) + 1
            call["intent"] = "slot_clarification"
            if misses == 1:
                if not re.search(
                    r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|first|second|third|fourth|last|noon)\b",
                    text,
                ):
                    return "I may have missed that. Were you asking about a time or something else?"
                choices = ", ".join(
                    datetime.fromisoformat(t).strftime("%I:%M %p")
                    for t in s["choices"][:3]
                )
                return f"I couldn't match that time. I have {choices}. Which works for you?"
            if misses == 2:
                return "Let's pause scheduling. Would you like to leave a message for staff?"
            if text in {"yes", "yes please", "okay", "sure"}:
                return staff_message(call)
            s["step"] = "date"
            s.pop("slot_misses", None)
            return "I'll leave the time open. What would you like help with?"
        s.pop("slot_misses", None)
        s["starts"] = chosen
        if s["action"] == "reschedule":
            return recap(s)
        if s.get("name"):
            if s.get("phone") and not s.get("phone_buffer"):
                if "age" in s:
                    return recap(s)
                s["step"] = "age"
                call["casual"] = "ask_age"
                return PERSONAL["age"]
            s["step"] = "phone"
            if s.get("phone_buffer"):
                return "Let's continue with the remaining digits of the mobile number."
            return ask_contact(call)
        s["step"] = "name"
        call["casual"] = "ask_name"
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
