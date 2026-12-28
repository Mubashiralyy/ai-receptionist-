"""Speak a verified reply locally if network speech does not arrive in time."""

import asyncio
from time import monotonic

from voice_agent.playback import render

FIRST_AUDIO_SECONDS = 1.55
STREAM_GAP_SECONDS = 1.25


class SpeechRecovery:
    def __init__(self, dialogue, wire):
        self.dialogue = dialogue
        self.wire = wire
        self.audio = wire.out.audio
        self.voice = getattr(self.audio, "voice", None)
        self.local = False
        self.started = monotonic()
        self.deadline = self.started + FIRST_AUDIO_SECONDS if self.voice else None
        self.audio.metrics["backup_ready"] = self.voice is not None

    def begin(self):
        if self.local or self.wire.started is not None or self.wire.out.playing:
            self.wire.interrupt()
        self.local = False
        self.started = monotonic()
        self.deadline = self.started + FIRST_AUDIO_SECONDS if self.voice else None

    def audio_received(self):
        if self.voice:
            self.deadline = monotonic() + STREAM_GAP_SECONDS

    def stop(self):
        self.deadline = None

    def due(self):
        return self.deadline is not None and monotonic() >= self.deadline

    def wait(self, limit):
        if self.deadline is None:
            return limit
        return min(limit, max(0, self.deadline - monotonic()))

    async def recover(self):
        wire = self.wire
        if wire.started is not None and (
            not wire.out.queue.empty()
            or getattr(self.audio.source, "queued_duration", 0) > 0.04
        ):
            # Packet gaps do not imply silence while buffered speech is playing.
            self.deadline = monotonic() + 0.15
            return
        self.stop()
        d = self.dialogue
        metrics = self.audio.metrics
        if d.pending:
            if d.bridge.state.get("awaiting_confirmation"):
                # A timer cannot stand in for the provider's committed end of turn.
                d.pending = None
                d.expected = "Please say yes to confirm or no to stop."
                d.guidance = None
            else:
                await d.submit()
                metrics["backend_ms"] = d.backend_ms
        reply = d.expected or "I missed that. Could you say it again?"
        try:
            async with asyncio.timeout(3):
                pcm, _ = await asyncio.to_thread(render, self.voice, reply)
        except Exception as error:  # noqa: BLE001 - keep provider audio on native voice failure
            metrics["backup_error"] = type(error).__name__
            # Keep accepting provider speech when the optional voice fails.
            return
        if wire.started is not None:
            wire.interrupt()
            metrics["stream_recoveries"] = metrics.get("stream_recoveries", 0) + 1
        else:
            wire.reset()
        self.local = True
        d.allowed = False
        d.injected = True
        d.guidance = None
        d.bridge.previous_wording = None
        elapsed = round((monotonic() - self.started) * 1000)
        metrics["local_recoveries"] = metrics.get("local_recoveries", 0) + 1
        metrics["reply_audio_ms"] = elapsed
        d.bridge.previous_audio_ms = elapsed
        wire.out.feed(pcm)
        wire.out.finish()
