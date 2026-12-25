"""The agent may speak freely only on a conversational clinic turn."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from voice_agent.deepgram_agent import Dialogue, conversational
from voice_agent.worker import Reception


def test_generated_wording_is_kept_for_the_next_turn():
    async def scenario():
        seen = []

        def post(request):
            seen.append(json.loads(request.content))
            if len(seen) == 1:
                state = {
                    "reply": "Yes, I can hear you. What day would work?",
                    "turn": 3,
                    "dialogue": {"topic": "connection", "resume": "date"},
                }
            else:
                state = {
                    "reply": "The clinic has no availability on Monday.",
                    "turn": 5,
                }
            return httpx.Response(200, json={**state, "id": "sample"})

        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8010", transport=httpx.MockTransport(post)
        ) as client:
            bridge = Reception(client)
            bridge.state = {"id": "sample", "turn": 1}
            agent = Dialogue(bridge, "Hi")
            send = AsyncMock()

            async def say(role, text):
                await agent.handle(
                    {"type": "ConversationText", "role": role, "content": text}, send
                )

            await say("user", "Hello?")
            await agent.handle(
                {
                    "type": "FunctionCallRequest",
                    "functions": [{"id": "a", "name": "clinic_turn"}],
                },
                send,
            )
            tool = json.loads(send.await_args.args[0]["content"])
            assert (
                tool["mode"] == "compose"
                and "day" in tool["follow_up"]
                and "reply" not in tool
            )
            await say("assistant", "I'm here and I hear you clearly.")
            assert agent.allowed
            await say("assistant", "What day suits you best?")
            assert agent.allowed
            await agent.handle({"type": "UserStartedSpeaking"}, send)
            await say("user", "Monday")
            assert (
                seen[1]["previous_wording"]
                == "I'm here and I hear you clearly. What day suits you best?"
            )
            assert agent.tool_result()["mode"] == "exact"
            await say("assistant", "I'm here and I hear you clearly.")
            assert not agent.allowed
            assert send.await_args.args[0]["message"] == bridge.state["reply"]
            await say("assistant", bridge.state["reply"])
            assert agent.allowed

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "text",
    [
        "I hear you. You're booked on Monday.",
        "I can hear you. Take antibiotics.",
        "I hear you. The fee is five thousand.",
        "I'm here. What's your password?",
        "I hear you. Your appointment is confirmed.",
        "I hear you. Your consultation costs 200.",
        "Hello! How can I help you?",
    ],
)
def test_connection_check_cannot_make_a_claim(text):
    assert not conversational(text, "connection")


def test_no_generated_wording_during_confirmation():
    async def scenario():
        clinic = SimpleNamespace(
            state={"awaiting_confirmation": True, "dialogue": {"topic": "connection"}},
            submit=AsyncMock(return_value="Check the details."),
        )
        agent = Dialogue(clinic, "Welcome.")
        send = AsyncMock()
        await agent.handle(
            {"type": "ConversationText", "role": "user", "content": "Hello?"}, send
        )
        assert agent.tool_result()["mode"] == "exact"
        await agent.handle(
            {
                "type": "ConversationText",
                "role": "assistant",
                "content": "Yes, I hear you.",
            },
            send,
        )
        assert not agent.allowed

    asyncio.run(scenario())


def test_connection_can_answer_immediately_but_still_requires_clinic_approval():
    async def scenario():
        clinic = SimpleNamespace(
            state={"dialogue": {"topic": "connection", "resume": "date"}},
            submit=AsyncMock(return_value="Yes, I hear you. What day suits you?"),
        )
        agent = Dialogue(clinic, "Welcome.")
        send = AsyncMock()

        async def say(role, text):
            await agent.handle(
                {"type": "ConversationText", "role": role, "content": text}, send
            )

        await say("user", "Hello? Can you hear me?")
        clinic.submit.assert_awaited_once_with("Hello? Can you hear me?")
        await say("assistant", "I hear you clearly, what day works best for you?")
        send.assert_not_awaited()
        assert agent.allowed and clinic.previous_wording
        clinic.state = {"awaiting_confirmation": True}
        clinic.submit.return_value = "Please confirm the details."
        await say("user", "Can you hear me?")
        await say("assistant", "I hear you. You're booked for Monday.")
        assert (
            not agent.allowed
            and send.await_args.args[0]["message"] == clinic.submit.return_value
        )

    asyncio.run(scenario())
