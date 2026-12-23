"""Match a stated visit reason to clinic departments without inferring a diagnosis."""

import re
from datetime import timedelta

from .booking import slots
from .conversation import prompt
from .database import now, rows

REASONS = {
    "dermatology": r"skin|acne|rash(?:es)?|eczema|pimples?|itch(?:y|ing)?|hair loss|hair fall|scalp|nails?|derma(?:tologist|tology)?|jild",
    "dentistry": r"dent(?:ist|al|istry)?|tooth(?:ache)?|teeth|gums?|cavit(?:y|ies)|daant|dant",
    "ophthalmology": r"eyes?|eyesight|vision|glasses|ophthalmolog(?:y|ist)|aankh",
    "orthopaedics": r"orthop(?:a?edics?|a?edist)|ortho|bones?|joints?|knees?|back(?:ache)?|ankles?|wrists?|shoulders?|hips?|ghutn[ae]|kamar",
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


def departments(text):
    matches = {
        key
        for key, pattern in REASONS.items()
        if re.search(rf"\b(?:{pattern})\b", text)
    }
    if len(matches) > 1:
        matches.discard("general medicine")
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


def offer(db, call, day, *, flexible=False):
    s = call["state"]
    ids = s.get("candidates") or [s["doctor"]]
    docs = [d for d in active_doctors(db) if d["id"] in ids]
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
            _, doc, options = min(matches, key=lambda x: x[0])
            s.update(
                step="slot",
                doctor=doc["id"],
                doctor_name=doc["name"],
                day=target.isoformat(),
                choices=[x.isoformat() for x in options],
            )
            prefix = (
                "That date is unavailable at the requested time. "
                if offset and day
                else ""
            )
            choices = ", ".join(x.strftime("%I:%M %p") for x in options[:3])
            return prompt(
                call,
                "slot",
                f"{prefix}Dr {doc['name']} in {doc['specialty']} has openings on {target:%A, %d %B} at {choices}.",
            )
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
    if len(doctors) == 1:
        s.update(doctor=doctors[0]["id"], doctor_name=doctors[0]["name"])
    return offer(db, call, day, flexible=s.pop("flexible", False))
