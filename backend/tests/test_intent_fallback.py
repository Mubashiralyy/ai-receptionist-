"""Optional LLM second opinion for unclear intent. Fully mocked, offline."""

from types import SimpleNamespace

import httpx
import pytest

from backend.app import intent, intent_fallback


def prediction(**over):
    base = {
        "intent": "other",
        "confidence": 0.3,
        "model": "test",
        "low": True,
        "margin": 0.05,
        "alternatives": [{"intent": "book_appointment", "confidence": 0.25}],
    }
    return {**base, **over}


def test_low_confidence_fallback_resolves_booking(monkeypatch):
    monkeypatch.setattr(intent, "predict", lambda text: prediction())
    monkeypatch.setattr(intent, "llm_interpret", lambda text: {"label": "book_appointment", "slots": {}})
    call = {}
    assert intent.classify(call, "doctor ko dikhana hai kal") == "book_appointment"
    assert call["prediction"]["fallback"] == "book_appointment"
    assert call["prediction"]["source"] == "ml+llm"


def test_near_tied_actions_fallback_resolves(monkeypatch):
    monkeypatch.setattr(
        intent,
        "predict",
        lambda text: prediction(
            intent="book_appointment",
            confidence=0.49,
            low=False,
            margin=0.06,
            alternatives=[{"intent": "cancel_appointment", "confidence": 0.43}],
        ),
    )
    monkeypatch.setattr(intent, "llm_interpret", lambda text: {"label": "cancel_appointment", "slots": {}})
    assert intent.classify({}, "cancel my visit please") == "cancel_appointment"


def test_fallback_unavailable_keeps_clarification(monkeypatch):
    monkeypatch.setattr(intent, "predict", lambda text: prediction())
    monkeypatch.setattr(intent, "llm_interpret", lambda text: None)
    assert intent.classify({}, "hmm woh wala kaam tha") == "clarify"


def test_fallback_cannot_do_the_negated_action(monkeypatch):
    monkeypatch.setattr(
        intent,
        "predict",
        lambda text: prediction(intent="cancel_appointment", confidence=0.9, low=False),
    )
    monkeypatch.setattr(intent, "llm_interpret", lambda text: {"label": "cancel_appointment", "slots": {}})
    assert (
        intent.classify({}, "do not cancel my appointment") == "clarify_action"
    )


def test_fallback_cannot_drop_a_stated_action(monkeypatch):
    monkeypatch.setattr(intent, "predict", lambda text: prediction())
    monkeypatch.setattr(intent, "llm_interpret", lambda text: {"label": "consultation_fees", "slots": {}})
    assert intent.classify({}, "book an appointment") == "clarify_action"


def test_high_confidence_never_calls_llm(monkeypatch):
    monkeypatch.setattr(
        intent,
        "predict",
        lambda text: prediction(
            intent="book_appointment", confidence=0.97, low=False, margin=0.9
        ),
    )

    def forbidden(text):
        raise AssertionError("LLM must not run for a clear turn")

    monkeypatch.setattr(intent, "llm_interpret", forbidden)
    call = {}
    assert intent.classify(call, "book an appointment") == "book_appointment"
    assert "fallback" not in call["prediction"]


SETTINGS = SimpleNamespace(
    groq_intent_fallback=True,
    groq_api_key="test-key",
    groq_model="openai/gpt-oss-20b",
)


def reply(content, status=200, headers=None):
    return httpx.Response(
        status,
        headers=headers or {},
        json={
            "choices": [
                {"finish_reason": "stop", "message": {"content": content}}
            ]
        },
        request=httpx.Request("POST", "https://api.groq.com"),
    )


@pytest.fixture(autouse=True)
def no_cooldown():
    intent_fallback._cooldown_until = 0.0
    yield
    intent_fallback._cooldown_until = 0.0


def test_llm_returns_only_a_known_label():
    sent = {}

    def post(url, **kwargs):
        sent.update(kwargs["json"])
        return reply("book_appointment")

    label = intent_fallback.llm_intent(
        "appointment leni hai", settings_obj=SETTINGS, post=post
    )
    assert label == "book_appointment"
    # Only the utterance and the fixed label list leave the machine.
    assert sent["messages"][1]["content"] == "appointment leni hai"


def test_llm_invalid_label_is_rejected():
    post = lambda url, **kwargs: reply("book it now, confirmed!")  # noqa: E731
    assert (
        intent_fallback.llm_intent("kuch kar dein", settings_obj=SETTINGS, post=post)
        is None
    )


def test_llm_provider_failure_falls_back_to_none():
    def post(url, **kwargs):
        raise httpx.ConnectTimeout("slow network")

    assert (
        intent_fallback.llm_intent("appointment chahiye", settings_obj=SETTINGS, post=post)
        is None
    )


def test_llm_rate_limit_cools_down():
    calls = []

    def post(url, **kwargs):
        calls.append(1)
        return reply("", status=429, headers={"retry-after": "90"})

    assert intent_fallback.llm_intent("visit karna hai", settings_obj=SETTINGS, post=post) is None
    assert intent_fallback.llm_intent("visit karna hai", settings_obj=SETTINGS, post=post) is None
    assert len(calls) == 1


@pytest.mark.parametrize(
    "text",
    [
        "my number is 03001234567 book it",
        "reference 42 cancel kar dein",
        "date of birth 5 january 1999",
        "email me at a@example.com",
    ],
)
def test_personal_details_are_never_sent(text):
    def post(url, **kwargs):
        raise AssertionError("personal details must stay local")

    assert intent_fallback.llm_intent(text, settings_obj=SETTINGS, post=post) is None


def test_fallback_off_by_default():
    off = SimpleNamespace(
        groq_intent_fallback=False, groq_api_key="test-key", groq_model="m"
    )

    def post(url, **kwargs):
        raise AssertionError("disabled fallback must not call the provider")

    assert intent_fallback.llm_intent("book please", settings_obj=off, post=post) is None


def test_llm_structured_slots_are_validated():
    post = lambda url, **kwargs: reply(  # noqa: E731
        "book_appointment|dermatology|evening|tomorrow")
    parsed = intent_fallback.llm_interpret(
        "skin dikhana hai kal shaam", settings_obj=SETTINGS, post=post)
    assert parsed == {
        "label": "book_appointment",
        "slots": {"specialty": "dermatology", "period": "evening",
                  "day": "tomorrow"},
    }
    bad = lambda url, **kwargs: reply(  # noqa: E731
        "check_appointment|astrology|midnight|funday")
    parsed = intent_fallback.llm_interpret(
        "meri appointment kab hai", settings_obj=SETTINGS, post=bad)
    assert parsed == {"label": "check_appointment", "slots": {}}
