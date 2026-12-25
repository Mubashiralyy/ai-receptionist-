"""Publish mono speech to the phone room and record only audio counters."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from livekit import rtc
from piper_tts.config import SynthesisConfig

RATE = 16000
BUFFER_MS = 360
STATUS = Path(__file__).resolve().parents[1] / ".local/phone-audio.json"


class SilentSpeechError(RuntimeError):
    pass


def render(voice, text):
    config = SynthesisConfig(volume=0.82)
    pcm = b"".join(
        chunk.audio_int16_bytes for chunk in voice.synthesize(text, syn_config=config)
    )
    rate = voice.config.sample_rate
    if pcm and rate != RATE:
        resampler = rtc.AudioResampler(rate, RATE)
        audio = rtc.AudioFrame(pcm, rate, 1, len(pcm) // 2)
        pcm = b"".join(f.data for f in [*resampler.push(audio), *resampler.flush()])
    peak = max(map(abs, memoryview(pcm).cast("h")), default=0)
    if peak < 32:
        raise SilentSpeechError("Piper produced no usable speech")
    return pcm, peak


class PhoneAudio:
    def __init__(self, voice):
        self.voice = voice
        self.stage = "starting"
        self.source = rtc.AudioSource(RATE, 1, queue_size_ms=BUFFER_MS)
        self.track = rtc.LocalAudioTrack.create_audio_track("reception", self.source)
        self.metrics = {
            "completed": 0,
            "interrupted": 0,
            "audio_ms": 0,
            "rtp_packets": None,
            "max_feed_gap_ms": 0,
            "ignored_overlap": 0,
        }

    def status(self, stage, error=None):
        self.stage = stage
        # One local snapshot. Never include room IDs, text, samples or exception messages.
        record = dict(self.metrics, stage=stage, utc=datetime.now(UTC).isoformat())
        if error is not None:
            record["error"] = type(error).__name__
        try:
            temp = STATUS.with_suffix(".tmp")
            temp.write_text(json.dumps(record), encoding="utf-8")
            temp.replace(STATUS)
        except OSError:
            pass  # Local monitoring must never block the call.

    async def connect(self, room):
        self.status("publishing")
        async with asyncio.timeout(12):
            publication = await room.local_participant.publish_track(
                self.track,
                rtc.TrackPublishOptions(
                    source=rtc.TrackSource.SOURCE_MICROPHONE, dtx=False, red=True
                ),
            )
            self.status("waiting_for_subscription")
            await publication.wait_for_subscription()
        self.status("subscribed")

    async def play(self, text, *, interrupt=None, greeting=False):
        self.status("synthesizing")
        started = monotonic()
        async with asyncio.timeout(15):
            pcm, peak = await asyncio.to_thread(render, self.voice, text)
        self.metrics["peak"] = peak
        self.metrics["synthesis_ms"] = round((monotonic() - started) * 1000)
        self.status("playing")
        # Each frame is 20 ms of signed 16-bit mono PCM. Pace via the native queue.
        width = 2 * RATE // 50
        protected = 60 if greeting else 0
        last_feed = None
        async with asyncio.timeout(len(pcm) / (2 * RATE) + 5):
            for index, offset in enumerate(range(0, len(pcm), width)):
                packet = pcm[offset : offset + width].ljust(width, b"\0")
                stopping = interrupt is not None and index >= protected and interrupt()
                if stopping:
                    # Finish at zero amplitude instead of dropping the queue mid-word.
                    packet = bytearray(packet)
                    samples = memoryview(packet).cast("h")
                    for i, sample in enumerate(samples):
                        samples[i] = int(sample * (1 - (i + 1) / len(samples)))
                now = monotonic()
                if last_feed is not None:
                    self.metrics["max_feed_gap_ms"] = max(
                        self.metrics["max_feed_gap_ms"], round((now - last_feed) * 1000)
                    )
                last_feed = now
                await self.source.capture_frame(
                    rtc.AudioFrame(packet, RATE, 1, RATE // 50)
                )
                self.metrics["audio_ms"] += 20
                if stopping:
                    self.metrics["interrupted"] += 1
                    break
            else:
                self.metrics["completed"] += 1
            await self.source.wait_for_playout()
        await self.record_stats()

    async def record_stats(self):
        # A sent packet count is useful evidence, but cannot prove handset playback.
        try:
            stats = await asyncio.wait_for(self.track.get_stats(), timeout=0.5)
            self.metrics["rtp_packets"] = sum(
                s.outbound_rtp.sent.packets_sent
                for s in stats
                if s.HasField("outbound_rtp")
            )
            for stat in stats:
                if stat.HasField("remote_inbound_rtp"):
                    received = stat.remote_inbound_rtp.received
                    self.metrics["packets_lost"] = received.packets_lost
                    self.metrics["jitter_ms"] = round(received.jitter * 1000)
        except Exception:  # noqa: BLE001 - LiveKit raises plain Exception for unavailable stats.
            self.metrics["rtp_packets"] = None
        self.status("ready")

    async def close(self):
        await self.source.aclose()
