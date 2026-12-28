"""Resolve roster questions against active clinicians, separate from booking authority."""

import re
from datetime import date

from .database import rows
from .matching import active_doctors, departments, offer

CLINICIANS = re.compile(
    r"\b(?:doctors?|drs?|clinicians?|consultants?|physicians?|specialists?|dentists?|surgeons?|team|staff|dermatologists?|cardiologists?)\b"
)
COUNT = re.compile(
    r"\b(?:how many|how much|total|number of|count|how large|how big|kitne|kitnay|kitny)\b"
)
OTHER = re.compile(
    r"\b(?:any(?:one|body)? (?:other|else)|other (?:ones?|doctors?|specialists?|dentists?|options?)|someone else|somebody else|different (?:doctor|one|clinician|dentist|specialist)|another (?:doctor|clinician|dentist|specialist)|who else|alternatives?|koi aur)\b"
)
ONLY = re.compile(
    r"\b(?:only (?:one|dr|doctor|dentist|clinician|specialist|option)|just (?:him|her|one)|no one else)\b"
)
RECOMMEND = re.compile(
    r"\b(?:suggest|recommend|choose for me|pick (?:a|one|someone)|anyone (?:is fine|will do)|you (?:pick|choose)|don'?t know (?:the |a |any )?name)\b"
)
NEGATIVE = re.compile(r"\b(?:don'?t|do not|not|no|rather not|someone else|instead)\b")


_GENERIC = """a an i and we do does you guys have is are there any which what kind of please give tell me your
available at clinic services service provide provided offer offered here can get for classes class list the in this also medical about facilities"""
SERVICE_WORDS = frozenset(_GENERIC.split())


def service_question(db, text, route):
    """Look up a specific public service before considering the whole catalogue."""
    if (
        not re.search(r"\b(?:services?|offer|provide|yoga|classes)\b", text)
        and route != "services"
    ):
        return None
    if re.search(
        r"\b(?:book|visit|appointment|doctors?|cost|fee|price|charge|insurance|emergency|cancel|reschedule)\b",
        text,
    ):
        return None
    terms = set(re.findall(r"[a-z]+", text)) - SERVICE_WORDS
    if not terms:
        return None
    catalog = rows(db, "select name,description,fee from services order by name")
    matches = [
        item
        for item in catalog
        if terms & set(re.findall("[a-z]+", item["name"].lower()))
    ]
    if matches:
        if len(matches) == 1:
            return f"Yes, we offer {matches[0]['name']}. {matches[0]['description']}"
        return (
            "We offer "
            + ", ".join(item["name"] for item in matches[:3])
            + ". Which would you like to hear about?"
        )
    if terms & {
        "doctors",
        "hours",
        "location",
        "specialty",
        "specialties",
        "parking",
        "walk",
        "pharmacy",
        "reports",
        "laboratory",
        "lab",
        "cbc",
    }:
        return None
    if "yoga" in terms:
        return "I don't see yoga on our current service list. I can take a message if you'd like staff to check."
    if len(terms) <= 3:
        return "I can't find that on our current service list. Could you tell me the name of the service another way?"


def roster_question(db, call, text, day=None):
    s = call["state"]
    if s.get("step") == "message" or re.search(
        r"\b(?:cancel|reschedule|delete|payment|handle|pass|speak to|talk to|connect|fees?|price|cost|charge|staff assistance|human|transfer|message)\b",
        text,
    ):
        return None
    route, line = call.get("plan") or (None, "")
    phrase = " ".join(
        re.findall(r"[\w']+", text.replace("’", "'").replace("dont'", "don't"))
    )
    ref = s.get("roster", {})
    focus = ref.get("focus") or s.get("doctor") or s.get("last_doctor")
    has_doc = bool(CLINICIANS.search(phrase))
    has_context = bool(focus or ref.get("specialty"))
    if COUNT.search(phrase) and has_doc:
        kind = "count"
    elif ONLY.search(phrase) and (has_context or has_doc):
        kind = "only"
    elif (
        (
            OTHER.search(phrase)
            or re.search(
                r"\b(?:don'?t|do not|rather not) want to (?:see|visit|book with) (?:this|that|the) (?:doctor|specialist|dentist)\b",
                phrase,
            )
        )
        and (has_context or has_doc)
        and not re.search(
            r"\b(?:another|more|second) (?:appointment|booking|visit)\b", phrase
        )
    ):
        kind = "alternative"
    elif RECOMMEND.search(phrase) and (has_context or has_doc):
        kind = "recommend"
    elif route in {"count", "only", "alternative", "recommend", "directory"} and (
        has_context or has_doc
    ):
        kind = route
    elif (
        re.search(r"\b(?:list|names of|who are|tell me about)\b", phrase)
        and re.search(r"\b(?:doctors|clinicians|dentists|specialists)\b", phrase)
        and "available" not in phrase
    ):
        kind = "directory"
    else:
        return None
    if kind == "count" and re.search(
        r"\b(?:phone|mobile|contact|call|telephone|address)\b", phrase
    ):
        return None
    docs = active_doctors(db)
    call["intent"] = kind
    if not docs:
        return "I don't see an active clinician on the roster right now. I can take a message for staff."
    selected = next((doc for doc in docs if doc["id"] == focus), None)
    explicit = departments(phrase)
    specialty = next(
        (d["specialty"] for d in docs if d["specialty"].lower() in explicit), None
    )
    if kind in {"only", "alternative", "recommend"} and not specialty:
        specialty = ref.get("specialty") or (
            selected["specialty"] if selected else None
        )
    if kind in {"only", "alternative", "recommend"} and not specialty:
        if not s.get("step"):
            s.update(step="concern", action="book", asked_reason=True)
        return "You don't need to know a doctor's name. What's the main reason for the visit?"
    if explicit and not specialty:
        return "I couldn't find an active doctor in that department. I can take a message for staff."
    pool = [d for d in docs if not specialty or d["specialty"] == specialty]
    history = call.get("transcript", [])
    previous = history[-2].get("intent") if len(history) > 1 else None
    if kind == "count":
        n = len(pool)
        if previous == "count":
            where = f"in {specialty}" if specialty else "across the whole clinic"
            return f"{n} in total {where}."
        scope = f"in {specialty}" if specialty else "at the clinic"
        if route == kind and line and n > 1:
            call["composed"] = True
            return line.replace("{count}", str(n)).replace("{scope}", scope)
        if specialty:
            return f"We have {n} active {'doctor' if n == 1 else 'doctors'} in {specialty}."
        total = len({d["specialty"] for d in docs})
        return f"We have {n} active doctors across {total} departments."
    if kind == "directory":
        names = ", ".join("Dr " + d["name"] for d in pool[:3])
        if len(pool) > 3:
            return f"We have {len(pool)} doctors. They include {names}. Which department would you like to hear about?"
        return (
            f"Our roster includes {names}."
            if names
            else "I don't see a doctor listed in that department."
        )
    if not pool:
        return f"I don't see an active doctor in {specialty} right now. I can take a message for staff."
    # A side query must never rewrite a chosen slot or attach it to another doctor.
    declined = (
        set(ref.get("declined", [])) if specialty == ref.get("specialty") else set()
    )
    if (
        kind == "alternative"
        and selected
        and (NEGATIVE.search(phrase) or "other" in phrase or "different" in phrase)
    ):
        declined.add(selected["id"])
    choices = [d for d in pool if d["id"] != focus and d["id"] not in declined]
    if kind == "recommend" and not choices and focus not in declined:
        choices = [d for d in pool if d["id"] not in declined]
    other = choices[0] if choices else None
    target = day or (date.fromisoformat(s["day"]) if s.get("day") else None)
    ref = {"specialty": specialty, "focus": focus, "declined": sorted(declined)}
    s["roster"] = ref
    if kind == "only" and len(pool) == 1 and not declined:
        if previous == "only":
            return f"Yes, our roster has just one doctor in {specialty}."
        return f"Yes. Dr {pool[0]['name']} is our only listed doctor in {specialty}."
    if s.get("action") == "book" and focus in declined and s.get("doctor") == focus:
        for key in ("choices", "doctor", "doctor_name", "candidates", "starts"):
            s.pop(key, None)
        s.update(step="concern", asked_reason=False)
    if not other:
        ref["staff_offer"] = True
        if kind == "recommend":
            return f"You don't need a name. I can ask staff about other options in {specialty}. Would you like to leave them a message?"
        if len(pool) == 1:
            return f"We only have one doctor in {specialty}. Would you like me to take a message for staff about other options?"
        return f"I don't see any more doctors in {specialty} on our roster. I can take a message for staff."
    lead = "No. " if kind == "only" else ""
    ref.update(suggested=other["id"])
    if target:
        ref["day"] = target.isoformat()
    return (
        lead
        + f"Dr {other['name']} also sees patients in {specialty}. Would you like me to check their openings?"
    )


def take_suggestion(db, call, text, day):
    """Only an explicit follow-up checks slots. It never reserves one."""
    s = call["state"]
    ref = s.get("roster") or {}
    if not ref.get("suggested"):
        return None
    if not re.fullmatch(
        r"(?:yes|sure|okay|ok|yeah|please|yes please|check (?:their |the |his |her )?(?:times?|slots|openings|availability)|go ahead|next available)",
        text,
    ) and not (day and len(text.split()) <= 3):
        return None
    if s.get("action") not in {None, "book"} or s.get("step") == "message":
        return None
    doc = next(
        (
            d
            for d in active_doctors(db)
            if d["id"] == ref["suggested"] and d["specialty"] == ref["specialty"]
        ),
        None,
    )
    if not doc:
        s.pop("roster", None)
        return "That doctor is no longer listed. I can check another option."
    s.pop("roster", None)
    s.pop("starts", None)
    s.update(
        action="book", doctor=doc["id"], doctor_name=doc["name"], candidates=[doc["id"]]
    )
    call["intent"] = "doctor_availability"
    target = day or (date.fromisoformat(ref["day"]) if ref.get("day") else None)
    return offer(db, call, target, flexible=True)
