"""Match a stated visit reason to clinic departments without inferring a diagnosis."""

import re
from datetime import datetime, timedelta

from .booking import slots
from .conversation import prompt
from .database import now, rows
from .spoken import TIME, spoken_choice

REASONS = {
    "dermatology": r"skin|acne|rash(?:es)?|eczema|pimples?|itch(?:y|ing)?|hair loss|hair fall|scalp|nails?|derma(?:tologist|tology)?|jild",
    "dentistry": r"dent(?:ist|al|istry)?|tooth(?:ache)?|teeth|gums?|cavit(?:y|ies)|daant|dant",
    "ophthalmology": r"eyes?|eyesight|vision|glasses|ophthalmolog(?:y|ist)|aankh",
    "orthopaedics": r"orthop(?:a?edics?|a?edist)|ortho|fractures?|fractured|bones?|joints?|knees?|back(?:ache)?|ankles?|wrists?|shoulders?|hips?|ghutn[ae]|kamar",
    "cardiology": r"heart|cardio(?:logy|logist)?",
    "paediatrics": r"child(?:ren)?|kids?|bab(?:y|ies)|infant|toddler|son|daughter|p(?:a?)ediatr(?:ics|ician)|bach[ae]",
    "gynaecology": r"gyn(?:a?ecolog(?:y|ist))?|women(?:'s)? health|menstrua\w*|periods|pregnan(?:t|cy)",
    "general medicine": r"general(?: medicine)?|family doctor|routine|check[ -]?up|physical exam|fever|cough|cold|flu|headache|stomach(?:ache)?|sore throat|blood pressure|diabetes|bukhar|khansi",
}

PERIODS = {"morning": (0, 12), "afternoon": (12, 17), "evening": (17, 24)}
FLEXIBLE = re.compile(
    r"\b(?:any ?(?:day|time)|earliest|soonest|whenever|next available|first available|as soon as possible)\b"
)
UNCERTAIN = re.compile(
    r"\b(?:not sure|don['’]?t know|do not know|no preference|any doctor|you choose|unsure|anyone|no idea|rather not|private|skip)\b"
)


def visit_reason(text):
    """Only keep a stated reason from a fixed vocabulary, never a caller transcript."""
    if re.search(r"\b(?:not|don't|no|without|private|skip)\b", text):
        return None
    if re.search(r"\b(?:check[ -]?up|routine|physical exam)\b", text):
        return "General checkup" if not departments(text) - {"general medicine"} else "Checkup"
    for pattern in REASONS.values():
        match = re.search(rf"\b(?:{pattern})\b", text)
        if match and match[0] not in {"general","family doctor","doctor","son","daughter","kids","child","children","baby"}:
            return match[0].capitalize()
    return None


def departments(text):
    matches = {
        key
        for key, pattern in REASONS.items()
        if re.search(rf"\b(?:{pattern})\b", text)
    }
    if len(matches) > 1:
        matches.discard("general medicine")
    # "My child has tooth pain" describes the patient and one concern.
    # Keep an explicit request for a paediatrician as a separate preference.
    if len(matches) > 1 and not re.search(r"\bp(?:a?)ediatr", text):
        matches.discard("paediatrics")
    return matches


def active_doctors(db):
    return rows(
        db,
        """select d.*,s.name specialty from doctors d join specialties s
        on d.specialty_id=s.id where d.active order by d.id""",
    )


def find_doctors(db, text):
    docs = active_doctors(db)
    tokens = set(re.findall("[a-z]+", text))
    named = [d for d in docs if set(d["name"].lower().split()) & tokens]
    if named:
        return named
    matches = departments(text)
    return [
        d
        for d in docs
        if d["specialty"].lower() in matches or d["specialty"].lower() in text
    ]


def remember_period(s, text):
    period = re.search(r"\b(morning|afternoon|evening)\b", text)
    clock = re.search(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?\s*m\b", text)
    if period or clock or FLEXIBLE.search(text) or "another time" in text:
        s.pop("period", None)
        s.pop("minute", None)
    if clock:
        minutes = (int(clock[1]) % 12 + (12 if clock[3] == "p" else 0)) * 60 + int(
            clock[2] or 0
        )
        s["minute"] = minutes
        s["relation"] = (
            "after" if "after" in text else "before" if "before" in text else "at"
        )
    elif period:
        s["period"] = period[1]


def fits(s, dt):
    if "minute" in s:
        t = dt.hour * 60 + dt.minute
        return {
            "at": t == s["minute"],
            "after": t > s["minute"],
            "before": t < s["minute"],
        }[s["relation"]]
    low, high = PERIODS.get(s.get("period"), (0, 24))
    return low <= dt.hour < high


def clinic_openings(db):
    """Answer clinic-wide availability without selecting a doctor for the caller."""
    docs = active_doctors(db)
    today = now().date()
    for offset in range(8):
        day = today + timedelta(days=offset)
        opening = []
        for doc in docs:
            if times := slots(db, doc["id"], day):
                opening.append((times[0], doc["name"], doc["specialty"]))
        if opening:
            examples = ", ".join(
                f"Dr {name} in {department} at {start:%I:%M %p}"
                for start, name, department in sorted(opening)[:3]
            )
            return (
                f"The earliest openings I can see for {day:%A, %d %B} are {examples}."
            )
    return "I don't see any openings in the next eight days. I can take a message for staff."


def show_options(s, later=False):
    """Keep the order callers heard and the clinician behind each opening."""
    schedules = s["schedules"]
    shown = s.get("shown", []) if later else []
    options = []
    for doc in schedules:
        times = [v for v in doc["times"] if [doc["id"], v] not in shown]
        if times:
            options.append((times[0], doc))
    if not options:
        return None
    # For equal start times put the clinician with more free slots first.
    options.sort(key=lambda x: (x[0], -len(x[1]["times"])))
    first, lead = options[0]
    day = datetime.fromisoformat(first)
    s.update(doctor=lead["id"], doctor_name=lead["name"], doctor_fee=lead.get("fee"))
    if len(options) == 1:
        choices = [(t, lead) for t in lead["times"] if [lead["id"], t] not in shown][:3]
        times = ", ".join(
            datetime.fromisoformat(t).strftime("%I:%M %p") for t, _ in choices
        )
        summary = f"Dr {lead['name']} in {lead['specialty']} has openings on {day:%A, %d %B} at {times}."
    else:
        choices = options[:2]
        labels = " or ".join(
            f"Dr {d['name']} at {datetime.fromisoformat(t):%I:%M %p}"
            for t, d in choices
        )
        summary = f"{day:%A, %d %B} openings in {lead['specialty']}. {labels}."
    s["choices"] = [t for t, _ in choices]
    s["choice_doctors"] = [d["id"] for _, d in choices]
    s["shown"] = shown + [[d["id"], t] for t, d in choices]
    s["slot_summary"] = summary
    s.pop("slot_misses", None)
    return summary


def pick_slot(s, text):
    """Resolve a spoken option first, then other actual times for the requested doctor."""
    if not s.get("schedules"):
        return spoken_choice(text, s["choices"])
    if re.search(
        r"\b(?:not|don't|instead of|before|after|except|none|neither)\b", text
    ):
        return None
    docs = s["schedules"]
    words = set(re.findall("[a-z]+", text))
    named = [d for d in docs if words.intersection(d["name"].lower().split())]
    if len(named) > 1 or (not named and words.intersection({"dr", "doctor"})):
        return None
    if named:
        docs = named
    offered = list(zip(s["choices"], s["choice_doctors"], strict=True))
    ordinal = re.search(r"\b(first|second|third)\b", text)
    if ordinal:
        index = ("first", "second", "third").index(ordinal[1])
        if index >= len(offered):
            return None
        offered = [offered[index]]
    if "noon" in words:
        text = re.sub(r"\bnoon\b", "12 pm", text)
    clock = TIME.search(re.sub(r"\b(first|second|third) one\b", "", text))
    if clock:
        if ordinal:
            # Ordinals refer to the spoken list, never a doctor's entire day.
            if spoken_choice(text, s["choices"]) != offered[0][0]:
                return None
        else:
            possible = {d["id"]: spoken_choice(text, d["times"]) for d in docs}
            matched = [(t, i) for t, i in offered if possible.get(i) == t]
            offered = matched or [(t, i) for i, t in possible.items() if t]
    elif not ordinal and not named:
        return None
    selected = [(t, d) for t, i in offered for d in docs if i == d["id"]]
    if len(selected) > 1 and len({t for t, _ in selected}) == 1:
        # Keep the exact time the caller requested for the next ordinal or name.
        s["choices"] = [t for t, _ in selected]
        s["choice_doctors"] = [d["id"] for _, d in selected]
        names = " or ".join("Dr " + d["name"] for _, d in selected)
        dt = datetime.fromisoformat(selected[0][0])
        s["slot_summary"] = f"{dt:%A at %I:%M %p} works with {names}. Which one?"
        s["clarify_doctor"] = True
    if len(selected) != 1:
        return None
    start, doctor = selected[0]
    s.update(doctor=doctor["id"], doctor_name=doctor["name"], doctor_fee=doctor.get("fee"))
    return start


def offer(db, call, day, *, flexible=False):
    s = call["state"]
    ids = s.get("candidates") or [s["doctor"]]
    docs = [d for d in active_doctors(db) if d["id"] in ids]
    s.pop("slot_misses", None)
    for key in ("schedules", "slot_summary", "choice_doctors", "shown"):
        s.pop(key, None)
    s.update(step="date", choices=[])
    if not docs:
        return "There is no active clinician for that request. Say staff assistance or start over."
    label = "Dr " + docs[0]["name"] if len(docs) == 1 else docs[0]["specialty"]
    if not day and not flexible and not s.get("period") and "minute" not in s:
        department = docs[0]["specialty"]
        detail = f" in {department}" if len(docs) == 1 else ""
        return prompt(call, "date", f"I can check {label}{detail}.")
    today = now().date()
    if day and day < today:
        return prompt(call, "date", "That date has passed.")
    start = day or today
    for offset in range(8):
        target = start + timedelta(days=offset)
        matches = []
        for d in docs:
            times = [
                t for t in slots(db, d["id"], target, s.get("patient")) if fits(s, t)
            ]
            if times:
                matches.append((times[0], d, times))
        if matches:
            matches.sort(key=lambda item: item[0])
            if docs[0]["specialty"].lower() != "general medicine":
                matches = matches[:1]
            s.update(
                step="slot",
                day=target.isoformat(),
                schedules=[
                    {
                        "id": d["id"],
                        "name": d["name"],
                        "specialty": d["specialty"],
                        "fee": d.get("fee"),
                        "times": [t.isoformat() for t in times],
                    }
                    for _, d, times in matches
                ],
            )
            prefix = "That date is unavailable. " if offset and day else ""
            return prompt(call, "slot", prefix + show_options(s))
    s.pop("minute", None)
    s.pop("period", None)
    s.pop("day", None)
    return prompt(
        call,
        "date",
        f"I found no matching openings for {label} over those eight days. Let's try a different time.",
    )


def choose_doctor(db, call, doctors, day, text):
    s = call["state"]
    if day:
        s["day"] = day.isoformat()
    if FLEXIBLE.search(text):
        s["flexible"] = True
    if not doctors:
        if departments(text):
            s.update(step="concern", asked_reason=True)
            return "I couldn't find an active clinician for that department. You can say general consultation or ask for staff."
        if UNCERTAIN.search(text) or s.get("asked_reason"):
            doctors = find_doctors(db, "general medicine")
            if not doctors:
                return "I can't find an active general clinician. You can ask for staff assistance."
        else:
            s.update(step="concern", asked_reason=True)
            return prompt(call, "concern")
    if len({d["specialty"] for d in doctors}) > 1:
        if not s.get("clarified"):
            s.update(step="concern", asked_reason=True, clarified=True)
            return "Which concern is the main reason for this visit? You can also say general consultation."
        doctors = find_doctors(db, "general medicine")
        if not doctors:
            return "Please ask for staff assistance so the clinic can help with this request."
    s.update(candidates=[d["id"] for d in doctors], step="date")
    if reason := visit_reason(text):
        s["visit_reason"] = reason
    if len(doctors) == 1:
        s.update(doctor=doctors[0]["id"], doctor_name=doctors[0]["name"], doctor_fee=doctors[0].get("fee"))
    return offer(db, call, day, flexible=s.pop("flexible", False))
