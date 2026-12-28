"""Route new requests with the local classifier. Rules can veto unsafe actions.

When the local model is unsure, an optional LLM second opinion may resolve
the label (see intent_fallback.py). On by default when a Groq key exists (GROQ_INTENT_FALLBACK=false disables it), it only ever returns
one of the classifier's labels, and the rule vetoes below still apply to
whatever it suggests. Clear, high-confidence turns never leave the machine.
"""

import re

from ml.inference import predict

from .intent_fallback import llm_interpret

OPERATIONS = {
    "book_appointment": "book",
    "check_appointment": "check",
    "cancel_appointment": "cancel",
    "reschedule_appointment": "reschedule",
}

# These checks may ask for clarification. They never select a different operation.
ACTION_WORDS = {
    "book": r"\b(?:book|make|reserve|schedule|new)\b",
    "cancel": r"\b(?:cancel|delete|call off|drop)\b",
    "reschedule": r"\b(?:reschedule|move|postpone|rebook|change|shift|badal)\b",
    "check": r"\b(?:check|confirm|verify|status|details|kab hai|kis time|chek)\b",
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
    "identity": r"(?:who are you|(?:can you |please )?(?:tell me (?:a (?:little|bit) )?about yourself|introduce yourself)|what(?:'s| is) your name|are you (?:a )?(?:robot|human|real person|bot|ai))",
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


def _second_opinion(call, text, actions, ml_intent):
    """Ask the optional LLM fallback; return a label the rules accept, or None."""
    parsed = llm_interpret(text)
    label = parsed["label"] if parsed else None
    call["prediction"]["fallback"] = label or "unavailable"
    if parsed and parsed.get("slots"):
        call["llm_slots"] = parsed["slots"]
    if not label or label in {"greeting", "other"}:
        return None
    if label in OPERATIONS:
        operation = OPERATIONS[label]
        # Never let the fallback perform the one action the caller negated,
        # or an action whose words are absent while another action was said.
        if NEGATED.search(text) and actions == {operation}:
            return None
        if actions and operation not in actions:
            return None
        # Switching to cancel/reschedule on a weak ML guess needs the caller
        # to have actually said an action word, or both models to agree.
        if (
            operation != "book"
            and not actions
            and label != ml_intent
        ):
            return None
    elif actions:
        # The caller clearly asked for an action; an information label
        # would silently drop that request.
        return None
    call["prediction"]["source"] = "ml+llm"
    return label


def classify(call, text):
    # The phone LLM selects a route, never patient data or permission to write.
    # Keep the trained classifier for browsers, missing tools and ambiguous cases.
    route = call.get("route")
    if route and (topic := social_topic(text)):
        return topic
    if route in OPERATIONS:
        actions = {
            key for key, pattern in ACTION_WORDS.items() if re.search(pattern, text)
        }
        if NEGATED.search(text) or len(actions) > 1:
            return "clarify_action"
        if actions == {OPERATIONS[route]}:
            return route
        if (
            not actions
            and route == "check_appointment"
            and re.search(r"\b(?:appointment|booking|visit|reference)\b", text)
        ):
            return route
        if (
            not actions
            and route == "book_appointment"
            and re.search(r"\b(?:appointment|visit|checkup|see a|see the)\b", text)
        ):
            return route
    elif route in {
        "consultation_fees",
        "doctor_information",
        "doctor_availability",
        "specialty_information",
        "service_information",
        "clinic_timings",
        "location_information",
    } and not any(re.search(p, text) for p in ACTION_WORDS.values()):
        return route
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
    unclear = None
    if actions and (len(actions) > 1 or NEGATED.search(text)):
        unclear = "clarify_action"
    elif result["low"]:
        unclear = "clarify_action" if actions else "clarify"
    elif intent in OPERATIONS:
        # Near-tied actions need an explicit choice, even when one clears the threshold.
        if (
            result.get("margin", 1.0) < 0.12
            and result.get("alternatives", [{}])[0].get("intent") in OPERATIONS
        ):
            unclear = "clarify_action"
        elif (actions and OPERATIONS[intent] not in actions) or NEGATED.search(text):
            unclear = "clarify_action"
        elif intent != "book_appointment" and not actions and result["confidence"] < 0.75:
            unclear = "clarify_action"
    if not unclear and intent == "other" and re.search(
        r"\b(?:appointment|booking|doctor|clinic|visit|checkup|fees?|timings?|"
        r"parking|specialist|department|dikha\w*|milna|poochna|madad)\b",
        text,
    ):
        # Free-form clinic talk the classifier shrugs at still deserves a
        # human-style reading before we offer the menu.
        unclear = "clarify"
    if unclear:
        # One optional second opinion before asking the caller to repeat
        # themselves. With the fallback off this is the old behaviour.
        return _second_opinion(call, text, actions, intent) or unclear
    return intent
