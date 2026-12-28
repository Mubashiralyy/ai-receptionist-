"""Browser language requests use public vocabulary or fixed topics, never patient fields."""

import atexit
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from threading import BoundedSemaphore
from typing import NamedTuple

import httpx

from .concierge import SYSTEM as DESK_SYSTEM
from .concierge import model_question, parse_plan
from .database import settings
from .small_talk import SYSTEM as CHAT_SYSTEM
from .small_talk import TOPICS, social_line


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
        "What's the main reason for your visit?",
        r"\b(?:reason|concern|brings|visit about)\b",
    ),
    "date": Wording(
        "Ask what day and time works for the caller.",
        "What day and time work for you?",
        r"(?=.*\b(?:day|date)\b)(?=.*\btime\b)",
    ),
    "slot": Wording(
        "Ask which of the offered times works for them. Allow a different day.",
        "Which time works?",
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
    "A brief acknowledgement such as Got it or Perfect is welcome; vary it and never repeat the same one twice in a row. "
    "Only the requested question and a short social acknowledgement are permitted. "
    "Do not add details, names, numbers, instructions, promises or medical information. "
    "Do not claim any action, collect private details or describe internal processing. "
    "Any verified facts are spoken separately. Return only the words to say, up to 16 words."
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


@cache
def _social_client():
    client = httpx.Client(
        limits=httpx.Limits(
            max_connections=3, max_keepalive_connections=3, keepalive_expiry=60
        )
    )
    atexit.register(client.close)
    return client


def _chat_post(*args, **kwargs):
    return _social_client().post(*args, **kwargs)


def generate(goal, topic=None, previous=None):
    """Return a checked line or None. The caller always has an offline reply."""
    global _cooldown_until
    if (
        not settings.groq_replies
        or not settings.groq_api_key
        or time.monotonic() < _cooldown_until
    ):
        return None
    planning = goal == "interpret"
    chat = planning or (goal == "small_talk" and topic in TOPICS)
    if planning:
        instruction = model_question(previous)
    elif chat:
        instruction = TOPICS[topic].instruction
        if previous == topic:
            instruction += " They asked again. Try a fresh answer."
    else:
        instruction, _, required = PROMPTS[goal]
    if topic in {
        "consultation_fees",
        "doctor_information",
        "clinic_timings",
        "service_information",
        "doctor_availability",
    }:
        instruction += " The caller asked about " + topic.replace("_", " ") + "."
    if not chat and previous in PROMPTS:
        if previous == goal:
            instruction += " This is a follow-up. Vary the phrasing without restarting."
        elif previous in {"date", "slot"}:
            instruction += " They were in the middle of choosing a " + previous + "."
    body = {
        "model": settings.groq_model,
        "messages": [
            {
                "role": "system",
                "content": DESK_SYSTEM if planning else CHAT_SYSTEM if chat else SYSTEM,
            },
            {"role": "user", "content": instruction},
        ],
        "max_completion_tokens": 256,
    }
    if settings.groq_model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    try:
        post = _chat_post if chat else httpx.post
        response = post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + settings.groq_api_key},
            json=body,
            timeout=httpx.Timeout(1.5, connect=0.8)
            if chat
            else httpx.Timeout(3, connect=1.5),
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
    if planning:
        return parse_plan(line, previous)
    if chat:
        return social_line(topic, line)
    if (
        re.fullmatch(r"[A-Za-z ,.'’!-]{5,178}\?", line)
        and len(line.split()) <= 16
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


# A slow provider may finish in the background, but can never make a second
# turn or access a caller's session. No backlog of social requests is queued.
_social_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="social")
_free = BoundedSemaphore(3)
SOCIAL_TIMEOUT = 0.85


def limited_generation(goal, topic, context, timeout):
    if not settings.groq_replies or not _free.acquire(blocking=False):
        return None
    try:
        job = _social_pool.submit(generate, goal, topic, context)
    except RuntimeError:
        _free.release()
        return None
    job.add_done_callback(lambda _: _free.release())
    try:
        return job.result(timeout=timeout)
    except TimeoutError:
        return None


@cache
def prepare_browser_language():
    """Initialize the reusable HTTP client off the first turn, without an API request."""
    if settings.groq_replies:
        _social_pool.submit(_social_client)


def interpret(public_question):
    return limited_generation("interpret", None, public_question, 1.15)


def finish_social(topic, previous, fallback):
    if topic not in TOPICS:
        return fallback, "Local"
    line = limited_generation(
        "small_talk", topic, previous if previous in TOPICS else None, SOCIAL_TIMEOUT
    )
    return (line, "Groq") if line else (fallback, "Local")


def finish(call, fallback):
    goal = call.get("goal")
    if goal:
        transcript = call.get("transcript", [])
        previous = transcript[-1].get("goal") if transcript else None
        line = generate(goal, call.get("intent"), previous)
        if line:
            return (call["facts"] + " " + line).strip(), "Groq"
    return fallback, "Local"
