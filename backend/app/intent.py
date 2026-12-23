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
    "wellbeing": r"(?:hi |hello |hey )?how (?:are you|are things|is it going)(?: doing)?(?: today)?",
    "thanks": r"(?:thank you|thanks)(?: very much| a lot| so much)?",
    "identity": r"(?:who are you|are you (?:a )?(?:robot|human|real person|bot|ai))",
}


def classify(call, text):
    result = predict(text)
    call["prediction"] = {
        k: result[k] for k in ("intent", "confidence", "model", "low")
    }
    intent = result["intent"]
    if intent == "emergency" and not result["low"]:
        return intent
    for topic, pattern in SOCIAL.items():
        if re.fullmatch(pattern, text):
            return topic
    actions = {a for a, pattern in ACTION_WORDS.items() if re.search(pattern, text)}
    if actions and (len(actions) > 1 or NEGATED.search(text)):
        return "clarify_action"
    if result["low"]:
        return "clarify_action" if actions else "clarify"
    if intent in OPERATIONS:
        if (actions and OPERATIONS[intent] not in actions) or NEGATED.search(text):
            return "clarify_action"
        if intent != "book_appointment" and not actions and result["confidence"] < 0.75:
            return "clarify_action"
    return intent
