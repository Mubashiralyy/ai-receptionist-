"""Check the actual job callback with simulated SIP, STT events and loopback responses."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from livekit.plugins import silero

from voice_agent import playback, worker


@pytest.mark.parametrize("utterance", ["Goodbye", "Thanks!", None])
def test_inbound_events(monkeypatch, tmp_path, utterance):
    subscribed = utterance is not None
    status = tmp_path / "audio.json"
    monkeypatch.setattr(playback, "STATUS", status)

    async def scenario():
        sent, peaks, events = [], [], {}
        boundary = []
        ready = asyncio.Event()
        done = asyncio.Event()
        cleanup = []

        def handle(request):
            # The HTTP handler never reaches a real clinic database.
            assert request.headers["x-voice-key"] == "offline-test"
            if sent:
                boundary.append(len(peaks))
                sent.append(json.loads(request.content))
                return httpx.Response(
                    200,
                    json={"id": "fake", "turn": 3, "done": True, "reply": "Goodbye."},
                )
            sent.append(request.url.path)
            return httpx.Response(
                200,
                json={
                    "id": "fake",
                    "turn": 1,
                    "reply": "Welcome to MediCare. How can I help you today?",
                },
            )

        transport = httpx.MockTransport(handle)
        client = httpx.AsyncClient(
            base_url="http://127.0.0.1:8000",
            transport=transport,
            headers={"x-voice-key": "offline-test"},
        )

        class Session:
            def __init__(self, **providers):
                self.providers = providers

            def on(self, event):
                def register(fn):
                    events[event] = fn

                return register

            async def start(self, **options):
                opts = options["room_options"]
                assert opts.audio_output is False
                assert opts.participant_identity == "test-sip"

        async def read(stream):
            async for event in stream:
                peaks.append(max(map(abs, event.frame.data)))
                if peaks[-1] > 500:
                    ready.set()

        readers = []

        async def publish(track, options):
            assert options.source == worker.rtc.TrackSource.SOURCE_MICROPHONE
            assert options.red and not options.dtx
            stream = worker.rtc.AudioStream(track, sample_rate=16000, num_channels=1)
            readers.append((stream, asyncio.create_task(read(stream))))

            async def subscribe():
                await asyncio.sleep(0.05)
                assert not sent and not ready.is_set()
                if not subscribed:
                    raise TimeoutError("private room name")

            return SimpleNamespace(wait_for_subscription=subscribe)

        class Context:
            proc = SimpleNamespace(
                userdata={
                    "voice": worker.PiperVoice.load(
                        str(worker.ROOT / ".local/voices/en_US-lessac-low.onnx")
                    ),
                    "vad": silero.VAD.load(),
                }
            )
            room = SimpleNamespace(
                name="mock-inbound",
                local_participant=SimpleNamespace(publish_track=publish),
            )

            async def connect(self):
                pass

            async def wait_for_participant(self):
                return SimpleNamespace(
                    kind=worker.rtc.ParticipantKind.PARTICIPANT_KIND_SIP,
                    identity="test-sip",
                )

            def add_shutdown_callback(self, fn):
                cleanup.append(fn)

        async def end_room(req):
            assert req.room == "mock-inbound"
            done.set()

        ctx = Context()
        ctx.api = SimpleNamespace(room=SimpleNamespace(delete_room=end_room))
        monkeypatch.setenv("VOICE_SECRET", "offline-test")
        monkeypatch.setenv("CLINIC_API", "http://127.0.0.1:8000")
        monkeypatch.setattr(worker.httpx, "AsyncClient", lambda **kwargs: client)
        monkeypatch.setattr(worker, "phone_config", lambda: ("groq", None))
        monkeypatch.setattr(worker, "AgentSession", Session)
        monkeypatch.setattr(worker.groq, "STT", lambda **kwargs: object())
        await worker.entry(ctx)
        try:
            if not subscribed:
                await asyncio.wait_for(done.wait(), 5)
                assert not sent and not ready.is_set()
                report = json.loads(status.read_text())
                assert report["stage"] == "waiting_for_subscription"
                assert report["error"] == "TimeoutError"
                assert "private room name" not in status.read_text()
                return
            await asyncio.wait_for(ready.wait(), 12)
            assert "user_state_changed" not in events
            for filler in ["Hello!", "Um...", "You."]:
                events["user_input_transcribed"](
                    SimpleNamespace(is_final=True, transcript=filler)
                )
            for final in [False, True]:
                events["user_input_transcribed"](
                    SimpleNamespace(is_final=final, transcript=utterance)
                )
            await asyncio.wait_for(done.wait(), 12)
        finally:
            for stream, reader in readers:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
                await stream.aclose()
            await cleanup[0]()
        assert len(readers) == 1
        assert max(peaks[: boundary[0]]) > 500
        assert max(peaks[boundary[0] + 20 :]) > 500
        report = json.loads(status.read_text())
        assert report["ignored_overlap"] == 3
        assert report["completed"] == (2 if utterance == "Thanks!" else 1)
        assert report["interrupted"] == (0 if utterance == "Thanks!" else 1)
        assert report["peak"] < 28000
        assert report["audio_ms"] > 1200
        assert "Goodbye" not in status.read_text()
        assert sent == ["/api/calls", {"turn": 1, "text": utterance}]
        assert client.is_closed

    asyncio.run(scenario())
