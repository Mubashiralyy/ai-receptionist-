"""Offline tests for the SIP audio path. No API keys or external calls."""

import asyncio
import math
from array import array
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from livekit import rtc

from voice_agent.deepgram_agent import Playout
from voice_agent.telephone_audio import MAX_WAIT_MS, TelephoneStream, encode_caller


def tone():
    samples = array(
        "h", (round(10000 * math.sin(i * 2 * math.pi * 440 / 8000)) for i in range(160))
    )
    return rtc.AudioFrame(samples.tobytes(), 8000, 1, 160)


def test_phone_payload_and_unaligned_stream():
    async def scenario():
        encoded = encode_caller(tone())
        assert len(encoded) == 160
        frames = []
        out = SimpleNamespace(
            audio=SimpleNamespace(metrics={}), feed=frames.append, finish=Mock()
        )
        stream = TelephoneStream(out)
        data = encoded * 25
        for off in range(0, len(data), 37):
            stream.receive(data[off : off + 37])
        stream.finish()
        decoded = b"".join(frames)
        assert abs(len(decoded) - 16000) <= 2
        assert 9000 < max(memoryview(decoded).cast("h")) < 11000
        out.finish.assert_called_once()
        assert stream.timer is None
        with pytest.raises(ValueError):
            encode_caller(rtc.AudioFrame(bytes(640), 16000, 1, 320))

    asyncio.run(scenario())


def test_pause_before_threshold_and_short_reply():
    async def scenario():
        out = SimpleNamespace(
            audio=SimpleNamespace(metrics={}),
            feed=Mock(),
            finish=Mock(),
            interrupt=Mock(),
        )
        stream = TelephoneStream(out)
        stream.receive(encode_caller(tone()))
        assert not out.feed.called
        stream.interrupt()
        out.interrupt.assert_called_once()
        await asyncio.sleep(MAX_WAIT_MS / 1000 + 0.05)
        assert not out.feed.called
        stream.receive(encode_caller(tone()))
        stream.finish()
        out.feed.assert_called_once()
        stream.receive(encode_caller(tone()))
        await asyncio.sleep(MAX_WAIT_MS / 1000 + 0.05)
        assert out.feed.call_count == 2
        stream.finish()
        assert out.feed.call_count == 2 and not stream.pending

    asyncio.run(scenario())


def test_recovery_waits_for_more_audio_only_after_a_stall():
    async def scenario():
        out = SimpleNamespace(
            audio=SimpleNamespace(metrics={}),
            feed=Mock(),
            finish=Mock(),
            interrupt=Mock(),
        )
        stream = TelephoneStream(out)
        packet = encode_caller(tone())
        stream.receive(packet * 16)
        assert out.feed.call_count == 1
        stream.finish()
        out.audio.metrics["max_playout_stall_ms"] = 100
        stream.receive(packet * 16)
        assert out.feed.call_count == 1
        assert stream.wait_ms == 320
        stream.receive(packet * 24)
        assert out.feed.call_count == 2
        stream.finish()
        stream.receive(packet)
        stream.interrupt()
        assert not stream.pending and stream.timer is None

    asyncio.run(scenario())


def test_jitter_buffer_and_drain():
    async def scenario():
        source = SimpleNamespace(
            clear_queue=Mock(),
            capture_frame=AsyncMock(),
            wait_for_playout=AsyncMock(),
            queued_duration=0.2,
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
        wire = TelephoneStream(out)
        task = asyncio.create_task(out.pump())
        try:
            wire.receive(encode_caller(tone()) * 6)
            assert out.queue.empty()
            wire.receive(encode_caller(tone()) * 10)
            assert not out.queue.empty()
            wire.finish()
            await asyncio.wait_for(out.queue.join(), 2)
            assert source.capture_frame.await_count == 16
            assert audio.metrics["audio_ms"] == 320 and audio.metrics["completed"] == 1
            assert audio.metrics["max_playout_stall_ms"] == 0
            assert source.capture_frame.await_args.args[0].sample_rate == 16000
        finally:
            wire.reset()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_good_audio_recovers_after_one_stall_and_reports_delay():
    from time import perf_counter

    async def scenario():
        out = SimpleNamespace(
            audio=SimpleNamespace(metrics={"playout_stalls": 1}),
            feed=Mock(),
            finish=Mock(),
        )
        bridge = SimpleNamespace()
        stream = TelephoneStream(out, bridge)
        for _ in range(3):
            stream.transcript_at = perf_counter() - 0.2
            stream.receive(encode_caller(tone()) * 40)
            stream.finish()
            assert bridge.previous_audio_ms >= 190
        stream.receive(encode_caller(tone()))
        assert stream.wait_ms < MAX_WAIT_MS
        stream.finish()
        out.audio.metrics["playout_stalls"] += 1
        stream.receive(encode_caller(tone()))
        assert stream.wait_ms == 320
        stream.finish()

    asyncio.run(scenario())
