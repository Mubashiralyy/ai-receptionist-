"""Route new requests with the local classifier. Rules can veto unsafe actions."""

import re

from ml.inference import predict

OPERATIONS = {
    "book_appointment": "book",
    "cancel_appointment": "cancel",
    "reschedule_appointment": "reschedule",
}

# These checks may ask for clarification. They never select a different operation.
ACTION_WORDS = {
    "book": r"\b(?:book|make|reserve|schedule|new)\b",
    "cancel": r"\b(?:cancel|delete|call off|drop)\b",
    "reschedule": r"\b(?:reschedule|move|postpone|rebook|change|shift|badal)\b",
}
NEGATED = re.compile(
    r"\b(?:don['’]?t|do not|never|not|no longer|instead of|without|nahi)\b"
)
SOCIAL = {
    "connection": r"(?:(?:can|could|do|did) you (?:still )?hear me(?: now| okay| clearly| alright)?|are you (?:still )?there|are you listening|am i audible|is anyone there|you there|hello there are you there)",
    "audio_issue": r"(?:i (?:can't|cannot|can t|cant|couldn't|couldn t|didn't|didn t) hear (?:you|that)|you(?: re| are|'re) (?:breaking up|cutting out)|your voice is breaking up)",
    "repeat": r"(?:sorry )?(?:(?:can|could|would) you )?(?:please )?(?:repeat(?: (?:that|it|your question|the times|yourself))?|say (?:that|it) again|what did you (?:say|ask)|what were you saying|i (?:missed|didn't catch|didn t catch) that)(?: please)?",
    "pause": r"(?:wait|hold on|hang on|one moment|just a (?:second|moment)|give me a (?:second|moment))(?: please)?",
    "wellbeing": r"how (?:are you|are things|is it going)(?: doing| feeling)?(?: today)?",
    "thanks": r"(?:thank you|thanks)(?: very much| a lot| so much)?",
    "identity": r"(?:who are you|are you (?:a )?(?:robot|human|real person|bot|ai))",
}


def social_topic(text):
    """Match a complete aside, never swallow a request following a greeting."""
    phrase = " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))
    rest = re.sub(
        r"^(?:(?:hi there|hello there|hi|hello|hey|good morning|good afternoon|good evening)\b *)+",
        "",
        phrase,
    )
    if not rest and phrase:
        return "greeting"
    return next(
        (topic for topic, pattern in SOCIAL.items() if re.fullmatch(pattern, rest)),
        None,
    )


def classify(call, text):
    result = predict(text)
    call["prediction"] = {
        k: result[k] for k in ("intent", "confidence", "model", "low")
    }
    if "margin" in result:
        call["prediction"]["margin"] = result["margin"]
    intent = result["intent"]
    if intent == "emergency" and not result["low"]:
        return intent
    if topic := social_topic(text):
        return topic
    actions = {a for a, pattern in ACTION_WORDS.items() if re.search(pattern, text)}
    if actions and (len(actions) > 1 or NEGATED.search(text)):
        return "clarify_action"
    if result["low"]:
        return "clarify_action" if actions else "clarify"
    if intent in OPERATIONS:
        # Near-tied actions need an explicit choice, even when one clears the threshold.
        if (
            result.get("margin", 1.0) < 0.12
            and result.get("alternatives", [{}])[0].get("intent") in OPERATIONS
        ):
            return "clarify_action"
        if (actions and OPERATIONS[intent] not in actions) or NEGATED.search(text):
            return "clarify_action"
        if intent != "book_appointment" and not actions and result["confidence"] < 0.75:
            return "clarify_action"
    return intent
