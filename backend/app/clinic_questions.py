"""Read-only clinic questions, including short follow-ups during scheduling."""

import re

from .database import one, rows
from .records import HOURS

ADDRESS = "Where is the clinic located?"
WALK_IN = "Can I walk in without an appointment?"
FACTS = {
    "location_information": ADDRESS,
    "clinic_timings": HOURS,
    "sunday_hours": "Do you open on Sunday?",
    "walk_in": WALK_IN,
    "parking": "Is parking available?",
}


def clinic_topic(text):
    """Prefer explicit, bounded topics over a guess based on 'clinic' alone."""
    text = " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))
    if re.search(r"\b(?:parking|car park|park my car)\b", text):
        return "parking"
    if re.search(
        r"\b(?:walk ins?|walkin|walkins|visit without an appointment|come in without an appointment)\b",
        text,
    ):
        return "walk_in"
    if re.search(
        r"\b(?:email|e mail|website|my address|my location|your name|cancel|reschedule)\b",
        text,
    ):
        return None
    if re.search(
        r"\b(?:(?:clinic|hospital|your|the|physical|street|exact) (?:s )?(?:address|location)|"
        r"(?:where|where's) (?:exactly )?(?:(?:are|is) )?(?:the |your |this )?(?:clinic|hospital|office|medicare|you|it|this|that|place)\b|"
        r"(?:where|how) (?:can|do) i (?:find|reach|get to) (?:you|the clinic|your clinic)|"
        r"(?:which|what) city (?:are you|is (?:it|the clinic))|(?:clinic|hospital|you|it) (?:is |are )?(?:located|situated|based))\b",
        text,
    ) or re.fullmatch(
        r"(?:and )?(?:where(?: exactly)?|address|location|directions|which city|in which city|whereabouts)(?: please)?",
        text,
    ):
        return "location_information"
    if re.fullmatch(
        r"(?:are |will )?(?:you(?: guys)?|the clinic|you all) (?:be )?(?:available|open|closed|working) (?:on )?sundays?(?: too| as well)?",
        text,
    ):
        return "sunday_hours"
    if re.search(
        r"\b(?:opening hours|working hours|clinic hours|your hours|the hours|clinic timings|timings|what time do you (?:open|close)|when do you (?:open|close)|are you open|is the clinic open)\b",
        text,
    ):
        return "sunday_hours" if "sunday" in text else "clinic_timings"
    if re.search(
        r"\b(?:about|describe|introduce|information (?:on|regarding)|what is|what's|what kind of clinic is) "
        r"(?:(?:your|you|the|this|our) )?(?:medicare )?(?:multi ?specialty )?(?:clinic|hospital|medicare)(?: please| in general| a bit| first)?$",
        text,
    ) or re.fullmatch(
        r"(?:general )?(?:clinic information|about the clinic|clinic details)", text
    ):
        return "clinic_overview"
    return None


def clinic_answer(db, topic, *, more=False):
    if topic == "clinic_overview":
        if more:
            services = rows(db, "select name from services order by name limit 3")
            if services:
                examples = ", ".join(row["name"] for row in services)
                return f"Our services include {examples}. I can also help with directions and opening hours."
        departments = rows(
            db,
            """select distinct s.name from specialties s
            join doctors d on d.specialty_id=s.id where d.active order by s.name""",
        )
        if not departments:
            return "This is MediCare Multispecialty Clinic. I can answer questions about services, opening hours and directions."
        examples = ", ".join(row["name"] for row in departments[:3])
        return (
            f"MediCare is a multispecialty clinic with {len(departments)} active departments, including {examples}. "
            "What would you like to know about us?"
        )
    fact = one(
        db,
        "select answer from faqs where lower(question)=lower(:question) order by id limit 1",
        question=FACTS[topic],
    )
    if fact:
        return fact["answer"]
    return "I don't have a verified answer for that. You can ask for staff assistance."
