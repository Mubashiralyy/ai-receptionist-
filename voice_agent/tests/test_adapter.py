import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from voice_agent.playback import RATE, SilentSpeechError, render
from voice_agent.worker import Reception, overlap_action


@pytest.mark.parametrize("pcm", [b"", bytes(3200)])
def test_silent_audio_rejected(pcm):
    voice = SimpleNamespace(
        config=SimpleNamespace(sample_rate=RATE),
        synthesize=lambda _, **kw: [SimpleNamespace(audio_int16_bytes=pcm)],
    )
    with pytest.raises(SilentSpeechError):
        render(voice, "Synthetic silence")


def test_alternate_voice_rate():
    voice = SimpleNamespace(
        config=SimpleNamespace(sample_rate=22050),
        synthesize=lambda _, **kw: [
            SimpleNamespace(audio_int16_bytes=b"\x00\x10" * 22050)
        ],
    )
    pcm, peak = render(voice, "Synthetic signal")
    assert abs(len(pcm) - 2 * RATE) < 4 and peak > 1000


@pytest.mark.parametrize(
    "words",
    [
        "stop",
        "yes",
        "no",
        "help",
        "cancel",
        "one",
        "I cannot breathe",
        "Hello, I need help",
    ],
)
def test_clear_speech_can_interrupt(words):
    assert overlap_action(words, greeting=True) == "interrupt"
    assert overlap_action(words, greeting=False) == "interrupt"


def test_bridge():
    def handler(req):
        if req.url.path == "/api/calls":
            return httpx.Response(200, json={"id": "abc", "turn": 1, "reply": "Hello"})
        assert req.url.path == "/api/calls/abc" and json.loads(req.content) == {
            "text": "bye",
            "turn": 1,
        }
        return httpx.Response(200, json={"reply": "Goodbye", "done": True})

    async def check():
        async with httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.MockTransport(handler)
        ) as c:
            b = Reception(c)
            assert await b.submit() == "Hello"
            assert await b.submit("bye") == "Goodbye"

    asyncio.run(check())
