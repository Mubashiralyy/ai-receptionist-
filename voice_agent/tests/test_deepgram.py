"""Synthetic Deepgram messages and PCM only. No credentials or network needed."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from voice_agent import worker
from voice_agent.deepgram_agent import Dialogue, Playout, settings


def transcript(text, role="user"):
    return {"type": "ConversationText", "role": role, "content": text}


def request(ident):
    return {
        "type": "FunctionCallRequest",
        "functions": [
            {
                "id": ident,
                "name": "clinic_turn",
                "client_side": True,
                "arguments": '{"text":"yes"}',
            }
        ],
    }


def test_tool_uses_only_the_observed_words_once():
    async def scenario():
        clinic = SimpleNamespace(
            state={},
            submit=AsyncMock(return_value="Please tell me the reason for your visit."),
        )
        agent = Dialogue(clinic, "Welcome.")
        send = AsyncMock()
        await agent.handle(request("invented"), send)
        clinic.submit.assert_not_awaited()
        await agent.handle({"type": "UserStartedSpeaking"}, send)
        await agent.handle(transcript("Book an appointment."), send)
        assert not agent.allowed
        await agent.handle(request("one"), send)
        await agent.handle(request("one"), send)
        await agent.handle(request("two"), send)
        clinic.submit.assert_awaited_once_with("Book an appointment.")
        messages = [call.args[0] for call in send.await_args_list]
        assert json.loads(messages[-1]["content"])["reply"] == agent.expected
        assert [
            m["message"] for m in messages if m["type"] == "InjectAgentMessage"
        ] == [agent.expected]
        assert messages[-2]["behavior"] == "interrupt"
        await agent.handle(transcript("You are booked for Monday.", "assistant"), send)
        assert not agent.allowed
        await agent.handle(transcript(agent.expected, "assistant"), send)
        assert agent.allowed

    asyncio.run(scenario())


def test_cancelled_and_replayed_confirmations():
    async def scenario():
        clinic = SimpleNamespace(
            state={"awaiting_confirmation": True},
            submit=AsyncMock(return_value="Confirmed."),
        )
        agent = Dialogue(clinic, "Please confirm.")
        send = AsyncMock()
        await agent.handle(transcript("Yes!"), send)
        await agent.handle(
            {"type": "FunctionCallCancelled", "functions": [{"id": "old"}]}, send
        )
        await agent.handle(request("old"), send)
        await agent.handle(request("new-id"), send)
        clinic.submit.assert_not_awaited()
        await agent.handle({"type": "UserStartedSpeaking"}, send)
        await agent.handle(request("abandoned"), send)
        clinic.submit.assert_not_awaited()
        await agent.handle(transcript("I confirm."), send)
        clinic.submit.assert_not_awaited()
        await agent.handle(request("commit"), send)
        await agent.handle(request("commit"), send)
        clinic.submit.assert_awaited_once_with("I confirm.")
        clinic.submit.reset_mock()
        await agent.handle(transcript("Yes, but I have chest pain."), send)
        clinic.submit.assert_awaited_once_with("Yes, but I have chest pain.")

    asyncio.run(scenario())


def test_audio_frames_and_interruption():
    async def scenario():
        source = SimpleNamespace(
            clear_queue=Mock(), capture_frame=AsyncMock(), wait_for_playout=AsyncMock()
        )
        audio = SimpleNamespace(
            source=source,
            status=Mock(),
            record_stats=AsyncMock(),
            metrics={
                "max_feed_gap_ms": 0,
                "completed": 0,
                "interrupted": 0,
                "audio_ms": 0,
            },
        )
        out = Playout(audio)
        out.feed(bytes(1280))
        out.interrupt()
        source.clear_queue.assert_called_once()
        out.feed(b"\x01\x02" * 150)
        out.feed(b"\x01\x02" * 180)
        out.finish()
        task = asyncio.create_task(out.pump())
        try:
            await asyncio.wait_for(out.queue.join(), 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert source.capture_frame.await_count == 2
        assert source.capture_frame.await_args.args[0].samples_per_channel == 320
        assert audio.metrics["audio_ms"] == 40 and audio.metrics["peak"] == 513
        assert audio.metrics["interrupted"] == audio.metrics["completed"] == 1
        audio.record_stats.assert_awaited_once()

    asyncio.run(scenario())


def test_dispatch_uses_deepgram_and_cleans_up(monkeypatch):
    async def scenario():
        spec = settings("Hello.")
        assert spec["audio"]["input"] == {"encoding": "mulaw", "sample_rate": 8000}
        assert spec["audio"]["output"] == {
            **spec["audio"]["input"],
            "container": "none",
        }
        tool = spec["agent"]["think"]["functions"][0]
        assert tool["defer_until_eot"] and set(tool["parameters"]["properties"]) == {
            "route"
        }
        cleanup = []
        caller = SimpleNamespace(kind=worker.rtc.ParticipantKind.PARTICIPANT_KIND_SIP)
        ctx = SimpleNamespace(
            room=SimpleNamespace(name="synthetic"),
            api=SimpleNamespace(room=SimpleNamespace(delete_room=AsyncMock())),
            proc=SimpleNamespace(userdata={}),
            connect=AsyncMock(),
            wait_for_participant=AsyncMock(return_value=caller),
            add_shutdown_callback=cleanup.append,
        )
        audio = SimpleNamespace(connect=AsyncMock(), close=AsyncMock())
        monkeypatch.setattr(worker, "PhoneAudio", lambda voice: audio)
        monkeypatch.setattr(worker, "phone_config", lambda: ("deepgram", "offline"))
        monkeypatch.setenv("VOICE_SECRET", "offline")
        monkeypatch.setenv("CLINIC_API", "http://127.0.0.1:8010")
        stopped = asyncio.Event()
        client = SimpleNamespace(aclose=AsyncMock())

        def new_client(**kwargs):
            assert kwargs["headers"]["X-Phone-Provider"] == "deepgram"
            return client

        async def converse(who, bridge, track, key):
            assert who == caller and track is audio and key == "offline"
            stopped.set()

        monkeypatch.setattr(worker.httpx, "AsyncClient", new_client)
        monkeypatch.setattr(worker, "converse", converse)
        await worker.entry(ctx)
        await asyncio.wait_for(stopped.wait(), 1)
        await cleanup[0]()
        audio.connect.assert_awaited_once_with(ctx.room)
        audio.close.assert_awaited_once()
        client.aclose.assert_awaited_once()

    asyncio.run(scenario())


def test_provider_failure_uses_only_offline_notice(monkeypatch):
    async def scenario():
        ctx = SimpleNamespace(
            room=SimpleNamespace(name="test"),
            api=SimpleNamespace(room=SimpleNamespace(delete_room=AsyncMock())),
        )
        audio = SimpleNamespace(
            stage="connecting_deepgram",
            voice=None,
            connect=AsyncMock(),
            source=SimpleNamespace(clear_queue=Mock()),
            play=AsyncMock(),
            status=Mock(),
        )
        error = ConnectionError("private failure")
        monkeypatch.setattr(worker, "converse", AsyncMock(side_effect=error))
        monkeypatch.setattr(worker, "local_voice", lambda: "offline")
        await worker.run_deepgram(ctx, None, None, audio, "offline")
        assert audio.voice == "offline"
        audio.play.assert_awaited_once()
        assert "private" not in audio.play.await_args.args[0]
        audio.status.assert_called_once_with("connecting_deepgram", error)
        ctx.api.room.delete_room.assert_awaited_once()

    asyncio.run(scenario())


def test_urdu_confirmation_also_requires_committed_turn():
    async def scenario():
        assert settings("Hello")["agent"]["listen"]["provider"]["language"] == "multi"
        clinic = SimpleNamespace(
            state={"awaiting_confirmation": True},
            submit=AsyncMock(return_value="Confirmed."),
        )
        agent = Dialogue(clinic, "Please confirm.")
        send = AsyncMock()
        await agent.handle(transcript("جی ہاں۔"), send)
        clinic.submit.assert_not_awaited()
        await agent.handle({"type": "UserStartedSpeaking"}, send)
        await agent.handle(request("interrupted"), send)
        clinic.submit.assert_not_awaited()

    asyncio.run(scenario())


def test_settings_bias_recognition_toward_number_opening():
    spec = settings("Welcome.")
    provider = spec["agent"]["listen"]["provider"]
    assert provider["model"] == "nova-3"
    assert "zero three" in provider["keyterms"]


def test_roman_urdu_number_fragment_skips_llm_routing():
    async def scenario():
        clinic = SimpleNamespace(
            state={"step": "phone", "llm_routing": True},
            submit=AsyncMock(return_value="Got it. Just 4 more digits."),
        )
        agent = Dialogue(clinic, "Welcome.")
        send = AsyncMock()
        await agent.handle(transcript("sifar teen char paanch"), send)
        clinic.submit.assert_awaited_once_with("sifar teen char paanch")

    asyncio.run(scenario())
