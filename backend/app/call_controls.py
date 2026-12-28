"""Handle conversation controls before interpreting a reply as a patient field."""

import re
from datetime import datetime

from .visit_flow import clear_group

STAFF = re.compile(
    r"\b(?:(?:transfer|connect|put|pass|hand|handle|switch|forward) (?:me|us|this call|the call|my call)\b(?:.{0,35}\b(?:to|over|through|someone else|somebody else)|$)"
    r"|(?:speak|talk)\s+(?:with|to)\s+(?:(?:an?|the|your|real|live|actual|human|staff|another) )*"
    r"(?:person|agent|staff|operator|receptionist|someone|somebody|human|manager|representative)"
    r"|(?:human|real|live) (?:agent|person|receptionist|operator|representative)"
    r"|(?:get|want|need|find) (?:me )?(?:(?:an?|the|your) )?(?:human|operator|staff member)"
    r"|leave (?:you |them )?a message|staff assistance)\b"
)
STOP_BOOKING = re.compile(
    r"\b(?:(?:don'?t|do not|no longer|didn'?t|never|not)\s+"
    r"(?:(?:want|need|wish|like|trying|going|looking|ready|ask(?:ed)?) (?:to |for )?)?"
    r"(?:(?:you to|an?|any|another|the|this|more|new|any more) )*"
    r"(?:book(?:ing)?|schedul(?:e|ing)|appointment|visit)s?|"
    r"stop (?:trying to |asking me to )?(?:book(?:ing)?|scheduling)|"
    r"forget (?:about )?(?:this|the) (?:booking|request)|no more appointments)\b"
)
NAME_QUESTION = re.compile(
    r"(?:and |so |sorry |actually )?(?:what(?:'s| is| was) (?:my|the patient'?s) (?:full )?name|"
    r"what name (?:did i (?:say|give you)|do you have)|(?:can|do|did) you (?:remember|know|have|repeat|tell me|get) my (?:full )?name|"
    r"(?:i (?:said|asked for)|tell me|repeat|remember) my name)(?: please| again)?"
)
REJECT_DOCTOR = re.compile(
    r"\b(?:didn'?t ask for|did not ask for|don'?t want|do not want|not with|stop (?:repeating|suggesting))"
    r"\s+(?:to see |to book with |an? |that |this |the )*(?:dr|doctor|dentist|him|her)\b"
)
TIMES = re.compile(
    r"\b(?:available times?|time slots?|(?:which|what) (?:other )?(?:times?|slots?) (?:are |do |can |have )|"
    r"(?:repeat|say|list|read|hear|give|tell|check|show)(?: me| us)?(?: the| those| your| available| appointment)* (?:times?|slots?|openings?|options)|"
    r"(?:didn'?t|did not|couldn'?t|could not|can'?t|cannot) (?:quite )?(?:hear|catch)|say (?:that |it )?again)\b"
)
FRUSTRATION = re.compile(
    r"\b(?:are you (?:dumb|stupid|even listening)|oh+ (?:my )?god|"
    r"(?:stop|why (?:are you|do you keep)) (?:repeating|asking|saying)|"
    r"you(?:'re| are) (?:not listening|not understanding|repeating)|"
    r"i (?:just|already) (?:said|told you|answered)|that'?s not what i (?:asked|said|meant))\b"
)


def wants_to_resume(text, state):
    """A continuation is neither a new visit nor consent to write."""
    if not state.get("step"):
        return False
    phrase = " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))
    if re.search(
        r"\b(?:never|don'?t|do not|not|another|other|more|new|someone|cancel|reschedule|change|instead|different|start over|from scratch)\b",
        phrase,
    ):
        return False
    if re.fullmatch(
        r"(?:okay |ok |so |please |let's |can we |now )*(?:continue|resume|go back|go ahead|where were we|pick up where we left off)(?: please| now)?",
        phrase,
    ):
        return True
    if state.get("action") != "book":
        return False
    return bool(
        re.fullmatch(
            r"(?:(?:yes|yeah|ok|okay|alright|all right|so|well|anyway|now|please|fine|then|right|sure|thanks|thank you|just|let's|let us|lets|can we|can you|could you|i want to|i'd like to|i would like to|i need to|go ahead and|go ahead with|actually) )*"
            r"(?:(?:get |go |come )?back to |(?:continue|resume|finish|complete|proceed|carry on|go on)(?: with| booking)? |(?:book|schedule|make|confirm)(?: me)? )"
            r"(?:(?:my|the|that|this|our|an?|same|previous|original|pending|earlier) )*"
            r"(?:appointment|booking|visit|slot|it|one)(?: for me)?(?: now| again| please| then| okay| ok)*"
            r"|(?:okay |ok |now |please |chalo |ab )*(?:meri )?appointment (?:phir se |dobara )?book kar (?:do|dein)"
            r"|(?:اب )?(?:میری )?اپائنٹمنٹ (?:دوبارہ )?بک کر (?:دو|دیں)",
            phrase,
        )
    )


def staff_message(call):
    # A request to speak to someone is not itself a message to be delivered.
    s = call["state"]
    if s.get("action") == "book" and s.get("step") != "message":
        s["before_message"] = s["step"]
    s["step"] = "message"
    call["intent"] = "human_assistance"
    return "I can't transfer you live. I can save a message for clinic staff. What would you like them to know? Include a callback number if you'd like a call back."


def controls(call, text):
    s = call["state"]
    step = s.get("step")
    batch = call["batch"]
    words = " ".join(re.findall(r"[\w']+", text.replace("’", "'")))
    if (
        STAFF.search(words)
        or (step != "message" and call.get("route") == "human_assistance")
    ) and not re.search(
        r"\b(?:don'?t|do not|not|never|no need to)\s+(?:(?:want|need) (?:to )?)?(?:transfer|connect|talk|speak|leave|staff|a human|an operator)\b",
        words,
    ):
        return staff_message(call)
    if STOP_BOOKING.search(words):
        clear_group(batch)
        s.clear()
        call["intent"] = "stop_request"
        if batch.get("booked"):
            return (
                "Okay, I'll stop here. Your earlier confirmed bookings are unchanged."
            )
        return (
            "Of course. I won't book anything. Is there something else I can help with?"
        )
    if NAME_QUESTION.fullmatch(words):
        call["intent"] = "repeat_name"
        # Only repeat a name the caller supplied here. Never fetch an identity
        # from a phone number, reference or prior call.
        if s.get("action") == "book" and s.get("name"):
            return f"I have the patient's name as {s['name']}."
        if batch.get("last_patient"):
            return (
                f"The name you gave for the last booking was {batch['last_patient']}."
            )
        return "I don't have a patient name from you on this call yet."
    if REJECT_DOCTOR.search(words) and s.get("action") == "book":
        call["intent"] = "decline_doctor"
        for key in (
            "doctor",
            "doctor_name",
            "choices",
            "candidates",
            "starts",
            "last_doctor",
            "slot_misses",
            "clarified",
        ):
            s.pop(key, None)
        s.update(step="concern", asked_reason=False)
        return "I'm sorry I kept suggesting that doctor. I'll set that aside. What would you like help with?"
    if FRUSTRATION.search(words):
        call["intent"] = "frustration"
        return "Sorry, I misunderstood. I'll stop repeating that. What would you like me to do instead?"
    if re.fullmatch(
        r"(?:i'm|i am|im|i do not|i don'?t) (?:not )?feel(?:ing)? (?:very )?(?:well|good)|i(?:'m| am| feel) (?:unwell|sick)",
        words,
    ) and re.search(r"not|don'?t|unwell|sick", words):
        call["intent"] = "concern"
        if s.get("action") == "book" and step in {"date", "slot", "doctor", "concern"}:
            s["step"] = "concern"
            for key in (
                "doctor",
                "doctor_name",
                "choices",
                "candidates",
                "slot_misses",
                "clarified",
            ):
                s.pop(key, None)
        return "I'm sorry you're feeling unwell. What's been bothering you?"
    if (
        step == "slot"
        and s.get("choices")
        and TIMES.search(words)
        and not re.search(
            r"\b(?:today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|dr|doctor|dentist|another day|other times|different|later|earlier|morning|afternoon|evening|before|after)\b|\d",
            words,
        )
    ):
        call["intent"] = "repeat"
        if s.get("slot_summary"):
            return s["slot_summary"]
        choices = [datetime.fromisoformat(t) for t in s["choices"][:3]]
        times = ", ".join(t.strftime("%I:%M %p") for t in choices)
        return f"For {choices[0]:%A, %d %B}, the times I offered were {times}."
    if step == "message" and words in {
        "ok",
        "okay",
        "yes",
        "yes please",
        "sure",
        "please",
        "go ahead",
    }:
        return "What message should I save for the clinic staff?"
