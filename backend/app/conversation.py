"""Generate conversational wording. No caller text, database values or tools are sent to Groq."""

import re
import time
from typing import NamedTuple

import httpx

from .database import settings


class Wording(NamedTuple):
    instruction: str
    fallback: str
    required: str


# Only these fixed instructions and local topic codes reach the provider.
PROMPTS = {
    "greeting": Wording(
        "The caller greeted you. Greet them and offer help.",
        "Hello! How may I help you today?",
        r"help|assist",
    ),
    "wellbeing": Wording(
        "The caller asked how you are. Answer warmly, thank them and offer help.",
        "I'm doing well, thanks for asking! How can I help you?",
        r"well|great|good|fine",
    ),
    "thanks": Wording(
        "The caller thanked you. Acknowledge them and ask if they need more help.",
        "You're welcome! Is there anything else I can help with?",
        r"welcome|pleasure|glad|happy",
    ),
    "clarify": Wording(
        "The request was unclear. Ask for a little more detail without guessing.",
        "Could you tell me a little more about what you need from the clinic?",
        r"tell|clarify|repeat|rephrase|explain|need|help",
    ),
    "clarify_action": Wording(
        "Ask which one they want to do: book, reschedule or cancel. Mention all three.",
        "Would you like to book, reschedule or cancel a visit?",
        r"(?=.*\bbook\b)(?=.*\b(?:reschedule|move)\b)(?=.*\bcancel\b)",
    ),
    "other": Wording(
        "Gently steer an unrelated request back to clinic questions.",
        "I can help with clinic information and appointments. What would you like to know?",
        r"clinic|appointment|reception",
    ),
    "concern": Wording(
        "Ask for a brief reason for the visit or main concern. Do not ask for a doctor, department or specialty.",
        "What's the main reason for your visit? A few words are enough, or say general checkup.",
        r"\b(?:reason|concern|brings|visit about)\b",
    ),
    "date": Wording(
        "Ask what day and time works for the caller.",
        "What day and time work for you? You can say next available.",
        r"(?=.*\b(?:day|date)\b)(?=.*\btime\b)",
    ),
    "slot": Wording(
        "Ask which of the offered times works for them. Allow a different day.",
        "Which time would work for you, or would you prefer another day?",
        r"\btime\b|\bslot\b",
    ),
    "info": Wording(
        "An answer was just provided. Ask if they have another question.",
        "What else can I help you with?",
        r"else|another|more|other",
    ),
}

SYSTEM = (
    "You write one brief conversational turn for MediCare's AI receptionist in plain spoken English. "
    "Phrase the requested response naturally, keeping its exact purpose. End with one question. "
    "Only the requested question and a short social acknowledgement are permitted. "
    "Do not add details, names, numbers, instructions, promises or medical information. "
    "Do not claim any action, collect private details or describe internal processing. "
    "Any verified facts are spoken separately. Return only the words to say, up to 28 words."
)
UNSAFE = re.compile(
    r"\b(?:booked|cancelled|canceled|scheduled|rescheduled|confirmed|reserved|done|complete\w*|"
    r"saved|sent|transferred|available|open|closed|costs?|fees?|rupees|free|pk[rt]|reference|"
    r"birth|password|phone|mobile|address|email|name|symptoms?|take|dose|medic\w*|treat\w*|"
    r"diagnos\w*|emergency|hospital|today at|tomorrow|morning|evening|dr|monday|tuesday|"
    r"wednesday|thursday|friday|saturday|sunday|yes|no)\b",
    re.IGNORECASE,
)
_cooldown_until = 0.0


def prompt(call, goal, facts=""):
    """Keep verified information verbatim, including during a side question."""
    call["goal"] = goal
    call["facts"] = facts
    return (facts + " " + PROMPTS[goal].fallback).strip()


def generate(goal, topic=None, previous=None):
    """Return a checked line or None. The caller always has an offline reply."""
    global _cooldown_until
    if (
        not settings.groq_replies
        or not settings.groq_api_key
        or time.monotonic() < _cooldown_until
    ):
        return None
    instruction, _, required = PROMPTS[goal]
    if topic in {
        "consultation_fees",
        "doctor_information",
        "clinic_timings",
        "service_information",
        "doctor_availability",
    }:
        instruction += " The caller asked about " + topic.replace("_", " ") + "."
    if previous in PROMPTS:
        if previous == goal:
            instruction += " This is a follow-up. Vary the phrasing without restarting."
        elif previous in {"date", "slot"}:
            instruction += " They were in the middle of choosing a " + previous + "."
    body = {
        "model": settings.groq_model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": instruction},
        ],
        "max_completion_tokens": 256,
    }
    if settings.groq_model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    try:
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + settings.groq_api_key},
            json=body,
            timeout=httpx.Timeout(3, connect=1.5),
        )
        if response.status_code == 429:
            delay = response.headers.get("retry-after", "")
            _cooldown_until = time.monotonic() + (
                max(60, int(delay)) if delay.isdecimal() else 60
            )
            return None
        response.raise_for_status()
        choice = response.json()["choices"][0]
        if choice["finish_reason"] != "stop":
            return None
        line = choice["message"]["content"].strip()
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ):
        _cooldown_until = time.monotonic() + 15
        return None
    if (
        re.fullmatch(r"[A-Za-z ,.'’!-]{5,178}\?", line)
        and len(line.split()) <= 28
        and re.search(required, line, re.IGNORECASE)
        and not UNSAFE.search(line)
        and not re.search(
            r"doctor|physician|specialt|department|diagnos", line, re.IGNORECASE
        )
        and (
            goal == "clarify_action"
            or not re.search(r"\b(cancel|reschedule|book|move)\b", line, re.IGNORECASE)
        )
    ):
        return line


def finish(call, fallback):
    goal = call.get("goal")
    if goal:
        transcript = call.get("transcript", [])
        previous = transcript[-1].get("goal") if transcript else None
        line = generate(goal, call.get("intent"), previous)
        if line:
            return (call["facts"] + " " + line).strip(), "Groq"
    return fallback, "Local"
