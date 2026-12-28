"""Patient isolation and sequential booking within a single active call."""

import re
from datetime import date, datetime

from fastapi import HTTPException

from .database import now, one, rows
from .matching import (
    active_doctors,
    choose_doctor,
    departments,
    find_doctors,
    remember_period,
)

COUNTS = {
    "two": 2,
    "both": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "do": 2,
    "teen": 3,
    "char": 4,
    "paanch": 5,
    "دو": 2,
    "تین": 3,
}
PEOPLE = r"appointments?|visits?|slots?|kids?|children|sons?|daughters?|patients?|people|members?|siblings?|bachon|bachay|bacha|beton|betiyon|بچوں|بچے|اپائنٹمنٹ"
MORE = re.compile(
    r"\b(?:another (?:one|appointment|visit|booking)|one more(?: (?:appointment|visit|booking)|(?= for | please\b|$))|next (?:child|patient|appointment)|also (?:book|schedule)|book (?:an? |one )?(?:appointment )?for (?:my|someone else)|ایک اور)\b"
)


def requested_visits(text):
    if re.search(
        r"\b(?:cancel|reschedule|don't|do not|not|never|fees?|cost|policy|already|had|previous|maximum|how many)\b",
        text,
    ):
        return 0
    m = re.search(
        rf"\b({'|'.join(COUNTS)}|[2-9]|[1-9]\d)\s+(?:of my |my |family |different |separate |back[ -]to[ -]back |dental |dentist |doctor |medical |clinic |general |pediatric |paediatric )?({PEOPLE})\b",
        text,
    )
    if m and (
        re.search(
            r"\b(?:book|schedule|need|want|make|appointments?|visits?|slots?|for|اپائنٹمنٹ)\b",
            text,
        )
        or text == m[0]
    ):
        return int(m[1]) if m[1].isdecimal() else COUNTS[m[1]]
    if re.search(
        r"\b(?:book|appointment|visit)\b.*\b(?:both of us|myself and my|me and my|my son and (?:my )?daughter)\b",
        text,
    ):
        return 2
    return 0


def save_patient(db, s):
    # Serialize matching for a shared family number. Never match on a phone or age alone.
    one(db, "select pg_advisory_xact_lock(hashtext(:phone))", phone=s["phone"])
    matches = rows(
        db,
        """select id,active,dob,reported_age,age_on from patients
        where phone=:phone and lower(name)=lower(:name) for update""",
        name=s["name"],
        phone=s["phone"],
    )
    today = now().date()
    if not matches:
        return one(
            db,
            """insert into patients(name,phone,reported_age,age_on)
            values(:name,:phone,:age,:today) returning id""",
            name=s["name"],
            phone=s["phone"],
            age=s["age"],
            today=today,
        )
    if len(matches) != 1 or not matches[0]["active"]:
        raise HTTPException(409)
    record = matches[0]
    if birth := record["dob"]:
        years = (
            today.year
            - birth.year
            - int((today.month, today.day) < (birth.month, birth.day))
        )
        if s["age"] != years:
            raise HTTPException(409)
    else:
        elapsed = today.year - record["age_on"].year
        months = (today - record["age_on"]).days
        difference = s["age"] - record["reported_age"]
        if not (
            max(0, elapsed - 1) <= difference <= min(elapsed + 1, (months + 364) // 365)
        ):
            raise HTTPException(409)
        one(
            db,
            "update patients set reported_age=:age,age_on=:today where id=:id returning id",
            age=s["age"],
            today=today,
            id=record["id"],
        )
    return record


def begin_group(db, call, text, day, count):
    batch = call["batch"]
    s = call["state"]
    # A new family request cannot inherit another group's scheduling preferences.
    clear_group(batch)
    s.clear()
    batch.update(remaining=count, total=count)
    if day:
        batch["day"] = day.isoformat()
    remember_period(s, text)
    if s.get("period"):
        batch["period"] = s["period"]
    if re.search(r"\b(?:child|children|kids?|sons?|daughters?|بچے|بچوں)\b", text):
        batch["children"] = True
    docs = find_doctors(db, text)
    if docs and not (batch.get("children") and departments(text) == {"paediatrics"}):
        batch["doctors"] = [d["id"] for d in docs]
    return first_step(db, call)


def first_step(db, call):
    batch = call["batch"]
    step = batch["total"] - batch["remaining"] + 1
    s = call["state"]
    s.clear()
    s.update(action="book", step="concern", day=batch.get("day"))
    if batch.get("period"):
        s["period"] = batch["period"]
    person = "child" if batch.get("children") else "patient"
    prefix = (
        f"Of course. Let's book all {batch['total']} visits one at a time. "
        if step == 1
        else ""
    )
    position = "the first" if step == 1 else ("the second" if step == 2 else "the next")
    if batch.get("doctors"):
        docs = [d for d in active_doctors(db) if d["id"] in batch["doctors"]]
        if docs:
            day = date.fromisoformat(s["day"]) if s.get("day") else None
            return (
                prefix
                + f"For {position} {person}, "
                + choose_doctor(db, call, docs, day, "")
            )
    s["asked_reason"] = True
    return prefix + f"What's the reason for {position} {person}'s visit?"


def after_booking(db, call, appointment):
    s = call["state"]
    batch = call["batch"]
    ref = appointment.get("voice_reference") or appointment["id"]
    batch["booked"] = batch.get("booked", 0) + 1
    batch["previous_phone"] = s["phone"]
    batch["last_reference"] = ref
    batch["last_patient"] = s["name"]
    fee = s.get("doctor_fee")
    doctor = s.get("doctor_name")
    starts = s.get("starts")
    s.clear()
    call["intent"] = "booking_completed"
    result = f"Booked. Your appointment reference is {ref}."
    if doctor and starts:
        when = datetime.fromisoformat(starts)
        result += (
            f" That is with Dr {doctor} on {when:%A, %d %B at %I:%M %p}, "
            "Pakistan time."
        )
    if doctor and fee:
        result += f" The consultation fee is {fee:,} rupees, payable at the clinic."
    result += (
        " Please arrive a few minutes early and bring any previous "
        "reports you have."
    )
    if batch.get("remaining", 1) > 1:
        batch["remaining"] -= 1
        return result + " " + first_step(db, call)
    clear_group(batch)
    return result + " Please keep it for any change. Is there anything else I can help with?"


def clear_group(batch):
    for key in ("total", "remaining", "children", "doctors", "day", "period"):
        batch.pop(key, None)
