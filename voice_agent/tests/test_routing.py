"""Synthetic provider events only. No real caller or cloud requests."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from voice_agent.deepgram_agent import (
    Dialogue,
    conversational,
    ready_socket,
    tool_route,
)


def test_route_is_the_only_model_input():
    assert tool_route({"arguments": '{"route":"chat"}'}) == "chat"
    for data in [
        {},
        {"text": "yes"},
        {"route": "book_appointment", "phone": "000"},
        {"route": "confirm"},
        {"route": "delete"},
        None,
        [],
        False,
        "broken",
    ]:
        assert tool_route({"arguments": data}) is None


def test_tool_routing_uses_observed_speech_and_never_replays():
    async def scenario():
        clinic = SimpleNamespace(
            state={"llm_routing": True}, submit=AsyncMock(return_value="I can help.")
        )
        agent = Dialogue(clinic, "Hello")
        send = AsyncMock()
        await agent.handle(
            {
                "type": "ConversationText",
                "role": "user",
                "content": "I want to make a visit",
            },
            send,
        )
        clinic.submit.assert_not_awaited()
        req = {
            "type": "FunctionCallRequest",
            "functions": [
                {
                    "id": "abc",
                    "name": "clinic_turn",
                    "arguments": '{"route":"book_appointment"}',
                }
            ],
        }
        await agent.handle(req, send)
        await agent.handle(req, send)
        clinic.submit.assert_awaited_once_with(
            "I want to make a visit", route="book_appointment"
        )
        assert (
            json.loads(send.await_args_list[0].args[0]["content"])["reply"]
            == "I can help."
        )

    asyncio.run(scenario())


def test_numeric_fragments_processed_immediately_and_only_once():
    async def scenario():
        clinic = SimpleNamespace(
            state={"llm_routing": True, "step": "phone"},
            submit=AsyncMock(return_value="Go ahead."),
        )
        agent = Dialogue(clinic, "Hello")
        send = AsyncMock()
        await agent.handle(
            {"type": "ConversationText", "role": "user", "content": "0345"}, send
        )
        clinic.submit.assert_awaited_once_with("0345")
        await agent.handle(
            {
                "type": "FunctionCallRequest",
                "functions": [
                    {
                        "id": "abc",
                        "name": "clinic_turn",
                        "arguments": '{"route":"continue"}',
                    }
                ],
            },
            send,
        )
        clinic.submit.assert_awaited_once()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "topic,phrase",
    [
        ("chat", "I like rainy days too. Is it raining where you are?"),
        ("ask_phone", "What mobile number can we use?"),
        ("ask_age", "How old is the patient?"),
        ("ask_name", "Could I have their name?"),
    ],
)
def test_natural_prompts(topic, phrase):
    assert conversational(phrase, topic)
    assert not conversational("You're booked for tomorrow. " + phrase, topic)
    assert not conversational("Take paracetamol. " + phrase, topic)
    assert not conversational("Call 000. " + phrase, topic)


def test_rejected_settings_retry_before_audio():
    async def scenario():
        first = SimpleNamespace(
            receive_json=AsyncMock(
                side_effect=[{"type": "Welcome"}, {"type": "Error"}]
            ),
            send_json=AsyncMock(),
        )
        second = SimpleNamespace(
            receive_json=AsyncMock(
                side_effect=[{"type": "Welcome"}, {"type": "SettingsApplied"}]
            ),
            send_json=AsyncMock(),
        )
        sessions = iter([first, second])

        @asynccontextmanager
        async def connect(*args, **kwargs):
            yield next(sessions)

        task = asyncio.create_task(asyncio.sleep(0, result="Welcome"))
        async with ready_socket(
            SimpleNamespace(ws_connect=connect), "offline", task
        ) as (socket, _, multi):
            assert not multi and socket is second
            assert (
                "language"
                not in second.send_json.await_args.args[0]["agent"]["listen"][
                    "provider"
                ]
            )

    asyncio.run(scenario())


def test_prompts_do_not_demand_extra_personal_details():
    assert not conversational("Could I have your full name?", "ask_name")
    assert not conversational("I'm here. What's your age?", "connection")
    assert not conversational("What's the reason and your age?", "concern")
    assert not conversational("What's your name and how old are you?", "ask_name")
