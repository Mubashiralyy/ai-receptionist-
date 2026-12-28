"""Use only answers from this booking draft and the current authenticated SIP session."""

import re
from datetime import datetime

from .language import patient_name
from .spoken import age_years, read_number

USE_LINE = re.compile(
    r"(?:(?:yes|yeah|sure|okay|please|just|you can|go ahead and|can you|could you|actually) )*"
    r"(?:use |take |keep |save |go with |book (?:with|on) )?"
    r"(?:(?:this|that|the same|my current|my calling) (?:phone |mobile )?number|"
    r"(?:the )?(?:number|one|phone) (?:that )?i(?:'m| am)? calling from|"
    r"(?:my |the )?caller id|this phone|this one|that one)(?: please)?"
)
OTHER_LINE = re.compile(
    r"(?:(?:no|please|actually) )?(?:(?:use|i'll give you|i want to use) )?"
    r"(?:a different|another|a new|different) (?:mobile |phone )?number"
)
YES = {"yes", "yeah", "yes please", "yes that's fine", "sure", "okay", "ok", "please do",
       "yes use it", "go ahead", "that's fine", "yes that's right", "haan", "ji haan"}


def offer_line(call, *, requested=False):
    """Suggest a contact, never an identity or authorization for an appointment."""
    s = call["state"]
    line = call.get("incoming_phone")
    if not line or s.get("action") != "book" or (not requested and (s.get("phone_buffer") or s.get("manual_contact"))):
        return None
    s["offered_ending"] = line[-4:]
    call["caller_prompt"] = True
    call["readback"] = "[Offered calling number]"
    return f"Can I use the number you're calling from, ending in {read_number(line[-4:])}?"


def line_choice(call, text, question):
    s = call["state"]
    if s.get("action") != "book" or s.get("step") != "phone":
        return None
    words = " ".join(re.findall(r"[\w']+", text.replace("’", "'")))
    line = call.get("incoming_phone")
    offered = s.get("offered_ending")
    if OTHER_LINE.fullmatch(words) or (offered and words in {
        "no", "no thanks", "no thank you", "nope", "not this number", "don't use it",
        "no use a different one", "not that one",
    }):
        s.pop("offered_ending", None)
        s["manual_contact"] = True
        return "manual"
    explicit = bool(USE_LINE.fullmatch(words))
    if not offered and words in {'this one','that one','the same number'}:
        return None
    if not explicit and not (offered and words in YES):
        return None
    if not line:
        s.pop("offered_ending", None)
        return "missing"
    history = call.get("transcript") or []
    if (not offered or line[-4:] != offered or question
            or not explicit and not (history and history[-1].get("caller_prompt"))):
        s.pop("manual_contact", None)
        return "ask"
    for key in ("phone_buffer","replace_digits","phone_restart","prefix_zero","offered_ending","manual_contact"):
        s.pop(key, None)
    s["phone"] = line
    s["from_line"] = True
    return "use"


def name_and_age(text):
    """Allow callers to supply both fields in either order, with an explicit age cue."""
    parts = re.split(r"\s*(?:,?\s+and\s+|,\s*|\s+(?=age(?:d)?\s))", text, maxsplit=1)
    if len(parts) == 2:
        for person, years in (parts, parts[::-1]):
            if not re.search(r"\b(?:age|aged|years?|old|i'm|i am|he is|she is)\b", years):
                continue
            age = age_years(years.replace("my age is ", ""))
            name = patient_name(person)
            if name and age is not None:
                return name, age
    return patient_name(text), None


def draft_question(call, text):
    """Answer questions about a selected visit without re-running scheduling."""
    s = call["state"]
    if s.get("action") != "book" or not s.get("starts") or s.get("step") not in {"name","phone","age","confirm"}:
        return None
    words = " ".join(re.findall(r"[\w']+", text.replace("’", "'")))
    if not re.fullmatch(
        r"(?:(?:sorry|wait|and|so|please|remind me|can you remind me|can you tell me) )*"
        r"(?:(?:what|which) (?:time|day|date|doctor|slot)(?: (?:was that|was it|did i (?:pick|choose|select)|"
        r"am i seeing|have i (?:picked|chosen)|is (?:it|my appointment|my visit)(?: (?:for|with))?))?|"
        r"who (?:am i (?:seeing|booked with)|is (?:my|the) doctor)|when (?:am i coming in|is my (?:visit|appointment))|"
        r"what (?:have we decided|have i picked|are the details so far))"
        r"(?: again| please)*", words
    ):
        return None
    call["intent"] = "draft_details"
    start = datetime.fromisoformat(s["starts"])
    return f"You picked Dr {s['doctor_name']} on {start:%A, %d %B at %I:%M %p}. It's not booked yet."
