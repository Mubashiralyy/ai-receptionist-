"""Read-only language understanding for browser calls. No access to patient records."""

import re

from .clinic_questions import clinic_topic
from .small_talk import social_line, topic_for

# Build a glossary of public words, never interpolate untrusted names, values,
# medical details, free-form personal messages or prior transcript lines.
PUBLIC_TERMS = """
a about accept accepting actually afternoon again ai all alone also alternative alternatives altogether
am an and another any anyone anything appointment appointments are as ask asked asking
assistant at available be besides best better bit bored born both busiest by can
cannot cats chat chatting check choice choices choose city class classes clinic clinician clinicians
coffee color colour come consultant consultants conversation cool could count created cricket curious currently
day days department departments did different do doctor doctors does dogs doing don't dont
each earlier earth eat else employed english enjoy entire everyone exactly explain fact facts
favorite favourite feel first folks food football for free friend friends from fun funny
games give glad good got great guess guys happy has have hear hello help
helpful here hey hi hobbies how human i if in ins instead interesting introduce
is it it's joke just kind kindly know lab languages last later laugh life
like list live living looking lot love made many may me meals mean meant
meet mind moon more morning most movie movies much music my need news next
nice no not now number of offer offers on one only open options or
other others our out overall parking people person pets physician physicians planet please practice
prefer provide provided provider providers provides real really reason recommend repeat right robot roster
said same say season see service services share should show sleep somebody someone something
sorry space speak specialist specialists sport sports staff stories story suggest sun sunny talk
talking tea team tell testing tests than that the their them then there they
think this time to today total travel try urdu us virtual walk walkin want
was we weather weekend welcome well what what's when where which who whole why
will with work working world would yoga you your yourself
"""
WORDS = frozenset(PUBLIC_TERMS.split())

ROUTES = {
    "count",
    "only",
    "alternative",
    "recommend",
    "services",
    "directory",
    "repeat",
    "chat",
    "resume",
    "local",
}
SYSTEM = """You understand a clinic reception conversation. Focus on the caller's current question. Respond on ONE line, exactly as in these examples.
Caller: how many clinicians in your team
count|We have {count} doctors {scope}.
Caller: how many doctor you have
count|There are {count} doctors {scope}.
Caller: is she the only doctor
only|
Caller: do you have someone else
alternative|
Caller: can you pick a specialist for me
recommend|
Caller: which doctors do you have
directory|
Caller: what services do you offer
services|
Caller: please repeat
repeat|
Caller: what is your favourite season
chat|I'd choose spring for the flowers. What about you?
Caller: please return to my appointment\nresume|\nAnswer all everyday social questions yourself beginning with chat| in under thirty words. Never invent personal experiences, clinic facts, numbers, medical advice or confirmations. Use {count} and {scope} literally for counts. For unclear requests or other operations reply local|. Never explain the format."""


def model_question(query):
    context = (
        "The caller is referring to a clinician. "
        if query["doctor"]
        and re.search(
            r"\b(?:doctor|physician|specialist|one|someone|somebody|other|else|only|alternative|another|suggest|recommend)\b",
            query["question"],
        )
        else ""
    )
    return context + "The caller now says: " + query["question"]


def public_question(text, state, previous):
    """Only reconstruct general public questions. Private and ambiguous input stays local."""
    if state.get("step") in {
        "name",
        "age",
        "ref",
        "dob",
        "verify_name",
        "lookup_name",
        "lookup_age",
        "lookup_pick",
        "confirm",
        "message",
    }:
        return None
    raw = text.casefold().replace("’", "'")
    if len(raw) > 220 or re.search(r"[\d@]|[^\x00-\x7f]", raw):
        return None
    if re.search(
        r"\b(?:name|number|phone|mobile|address|location|email|age|born|patient|birthday|emergency|pain|symptoms?|medicine|treatment|dose|diagnos\w*|book|cancel|reschedule|end call|goodbye|transfer|operator|human|real person|speak to|talk to|call me|dr|mr|mrs|ms)\b",
        raw,
    ):
        return None
    tokens = re.findall(r"[a-z]+(?:'[a-z]+)?", raw)
    if not tokens or len(tokens) > 34:
        return None
    known = [token for token in tokens if token in WORDS]
    if len(known) < 2 or len(known) < len(tokens) * 0.8:
        return None
    phrase = " ".join(known)
    if not re.search(
        r"\b(?:who|how|what|where|when|why|which|is|are|can|could|do|does|would|tell|give|any|total|doctor|doctors|specialists|clinician|services|other|someone|suggest|recommend|think|favorite|favourite|else|conversation|chat)\b",
        phrase,
    ):
        return None
    if (
        clinic_topic(raw)
        or topic_for(raw, previous)
        or phrase
        in {
            "can you hear me",
            "do you hear me",
            "are you there",
            "where is it",
            "tell me about yourself",
        }
    ):
        return None
    return {
        "question": phrase,
        "topic": previous if previous in ROUTES else None,
        "doctor": bool(
            state.get("doctor") or state.get("last_doctor") or state.get("roster")
        ),
        "booking": state.get("action") == "book",
    }


COUNT_WORDS = frozenset(
    (
        "we",
        "have",
        "there",
        "are",
        "doctors",
        "doctor",
        "clinicians",
        "clinician",
        "active",
        "currently",
        "altogether",
        "in",
        "total",
        "right",
        "now",
        "on",
        "our",
        "team",
        "working",
        "that",
        "s",
        "a",
        "of",
        "with",
        "us",
        "specialists",
        "specialist",
    )
)


def parse_plan(line, query):
    action, _, answer = line.strip().partition("|")
    action = action.strip().lower()
    if action not in ROUTES or action == "local":
        return None
    answer = answer.strip()
    if action == "chat":
        # Do not let a partial or masked question become a guess about the clinic.
        if re.search(
            r"\b(?:clinic|doctors?|service[s]?|specialists?|patients?|staff|consultants?|team|available|appointments?|department[s]?)\b",
            query["question"],
        ):
            return None
        answer = social_line("chat", answer)
        if not answer or re.search(
            r"\b(?:prescri\w*|pills?|dosage|diagnos\w*|therapy|emergency|insulin|aspirin|ibuprofen|opening|fee|price|rupees|hours|bookings?)\b",
            answer,
            re.IGNORECASE,
        ):
            return None
    elif action == "count":
        # Substitute only the two verified fields. No quantities, invented
        # qualifiers, arbitrary format strings or generated clinician names.
        rest = answer.replace("{count}", "").replace("{scope}", "")
        if (
            answer.count("{count}") != 1
            or answer.count("{scope}") != 1
            or not re.fullmatch(r"[a-zA-Z ,.'?!-]{3,120}", rest)
            or not set(re.findall("[a-z]+", rest.lower())) <= COUNT_WORDS
        ):
            answer = ""
    else:
        answer = ""
    return action, answer
