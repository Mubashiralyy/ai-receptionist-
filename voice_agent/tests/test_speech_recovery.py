"""Synthetic phone events only, no model, provider, database or microphone."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest

from voice_agent import speech_recovery
from voice_agent.deepgram_agent import Dialogue, Playout, receive

PCM = b"\x00\x20" * 320


def message(kind, **data):
    return SimpleNamespace(
        type=aiohttp.WSMsgType.TEXT, json=lambda: {"type": kind, **data}
    )


def transcript(text, role="user"):
    return message("ConversationText", role=role, content=text)


def tool():
    return message(
        "FunctionCallRequest",
        functions=[
            {"name": "clinic_turn", "id": "late", "arguments": '{"route":"continue"}'}
        ],
    )


def setup_call(monkeypatch, **state):
    incoming = asyncio.Queue()
    ws = SimpleNamespace(receive=lambda **kw: incoming.get(), send_json=AsyncMock())
    clinic = SimpleNamespace(
        state={"llm_routing": True, **state},
        submit=AsyncMock(return_value="Verified reply."),
    )
    audio = SimpleNamespace(
        metrics={"interrupted": 0, "completed": 0, "audio_ms": 0, "max_feed_gap_ms": 0},
        voice=object(),
        status=Mock(),
        record_stats=AsyncMock(),
        source=SimpleNamespace(
            clear_queue=Mock(),
            capture_frame=AsyncMock(),
            wait_for_playout=AsyncMock(),
            queued_duration=0,
        ),
    )
    out = Playout(audio)
    dialogue = Dialogue(clinic, "Welcome.")
    render = Mock(return_value=(PCM, 8192))
    monkeypatch.setattr(speech_recovery, "FIRST_AUDIO_SECONDS", 0.05)
    monkeypatch.setattr(speech_recovery, "STREAM_GAP_SECONDS", 0.05)
    monkeypatch.setattr(speech_recovery, "render", render)
    asyncio.create_task(out.pump())
    task = asyncio.create_task(receive(ws, dialogue, out))
    return incoming.put_nowait, clinic, audio, render, task


async def until(condition):
    async with asyncio.timeout(3):
        while not condition():
            await asyncio.sleep(0.005)


def test_silence_recovery_blocks_late_duplicate_and_allows_next_turn(monkeypatch):
    async def scenario():
        send, clinic, audio, render, task = setup_call(monkeypatch)
        send(transcript("What are your hours?"))
        await until(lambda: audio.metrics["completed"] == 1)
        render.assert_called_once_with(audio.voice, "Verified reply.")
        send(tool())
        send(transcript("Verified reply.", "assistant"))
        send(SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=b"\x80" * 320))
        send(message("AgentAudioDone"))
        await asyncio.sleep(0.08)
        clinic.submit.assert_awaited_once_with("What are your hours?")
        assert audio.metrics["audio_ms"] == 20
        assert audio.metrics["local_recoveries"] == 1
        send(message("UserStartedSpeaking"))
        send(transcript("One more question"))
        send(transcript("Verified reply.", "assistant"))
        send(SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=b"\x80" * 320))
        send(message("AgentAudioDone"))
        await until(lambda: audio.metrics["completed"] == 2)
        assert audio.metrics["audio_ms"] == 60
        assert clinic.submit.await_count == 2
        render.assert_called_once()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_stalled_stream_recovers_after_queue_drains(monkeypatch):
    async def scenario():
        send, clinic, audio, render, task = setup_call(monkeypatch)
        send(transcript("Where are you?"))
        send(transcript("Verified reply.", "assistant"))
        send(SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=b"\x80" * 3200))
        await until(lambda: audio.metrics["completed"] == 1)
        assert audio.metrics["stream_recoveries"] == 1
        render.assert_called_once_with(audio.voice, "Verified reply.")
        clinic.submit.assert_awaited_once()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel", [True, False])
def test_delayed_or_cancelled_consent_is_never_submitted_on_timeout(
    monkeypatch, cancel
):
    async def scenario():
        send, clinic, audio, render, task = setup_call(
            monkeypatch, awaiting_confirmation=True
        )
        send(transcript("yes"))
        if cancel:
            send(message("FunctionCallCancelled", functions=[{"id": "cancelled"}]))
        await until(lambda: audio.metrics["completed"] == 1)
        send(tool())
        await asyncio.sleep(0.05)
        clinic.submit.assert_not_awaited()
        assert "Verified" not in render.call_args.args[1]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_spoken_fragments_submitted_before_next_speech_event():
    async def scenario():
        clinic = SimpleNamespace(
            state={"llm_routing": True, "step": "phone"},
            submit=AsyncMock(return_value="Go ahead."),
        )
        dialogue = Dialogue(clinic, "Hello")
        for phrase in ("four five", "It's 03 before 45", "double one two"):
            await dialogue.handle(transcript(phrase).json(), AsyncMock())
            await dialogue.handle({"type": "UserStartedSpeaking"}, AsyncMock())
        assert [c.args[0] for c in clinic.submit.await_args_list] == [
            "four five",
            "It's 03 before 45",
            "double one two",
        ]

    asyncio.run(scenario())


def test_silence_padding_and_audio_done_still_trigger_backup(monkeypatch):
    async def scenario():
        send, clinic, audio, render, task = setup_call(monkeypatch)
        send(transcript("Where is reception?"))
        send(transcript("Verified reply.", "assistant"))
        send(SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=b"\xff\x7f" * 160))
        send(message("AgentAudioDone"))
        await until(lambda: audio.metrics["completed"] == 1)
        assert audio.metrics["local_recoveries"] == 1
        render.assert_called_once_with(audio.voice, "Verified reply.")
        clinic.submit.assert_awaited_once()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
