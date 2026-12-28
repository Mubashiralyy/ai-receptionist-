"""G.711 telephone audio on the Deepgram socket. LiveKit playback stays 16 kHz."""

import asyncio
import audioop
from time import perf_counter

from voice_agent.playback import RATE

PHONE_RATE = 8000
BYTES_PER_MS = PHONE_RATE // 1000
START_MS = 300
MAX_WAIT_MS = 160
RECOVERY_MS = 800
RECOVERY_WAIT_MS = 320


def encode_caller(frame):
    """The LiveKit input stream already supplies narrowband mono PCM."""
    if frame.sample_rate != PHONE_RATE or frame.num_channels != 1:
        raise ValueError("Unexpected caller audio format")
    return audioop.lin2ulaw(bytes(frame.data), 2)


class TelephoneStream:
    """Absorb uneven first packets without delaying a complete short response."""

    def __init__(self, out, bridge=None):
        self.bridge = bridge
        self.clean = 0
        self.last_stalls = 0
        self.out = out
        self.metrics = out.audio.metrics
        self.metrics.update(audio_codec="G.711 mu-law", max_receive_gap_ms=0)
        self.reserve = START_MS
        self.wait_ms = MAX_WAIT_MS
        self.timer = None
        self.pending = bytearray()
        self.started = None
        self.last = None
        self.rate_state = None
        self.transcript_at = None
        self.streaming = False

    def receive(self, packet):
        if not packet:
            return
        now = perf_counter()
        if self.last is not None:
            gap = round((now - self.last) * 1000)
            self.metrics["max_receive_gap_ms"] = max(
                self.metrics["max_receive_gap_ms"], gap
            )
        self.last = now
        if self.streaming:
            self._decode(packet)
            return
        if self.started is None:
            self.started = now
            if self.transcript_at is not None:
                self.metrics["reply_audio_ms"] = round(
                    (now - self.transcript_at) * 1000
                )
            # A packet gap is harmless while enough decoded speech remains.
            # Increase the reserve only after a measured underrun on this call.
            stalls = self.metrics.get(
                "playout_stalls", int(self.metrics.get("max_playout_stall_ms", 0) > 40)
            )
            if stalls > self.last_stalls:
                self.clean = 0
                self.reserve = RECOVERY_MS
                self.wait_ms = RECOVERY_WAIT_MS
            elif self.clean >= 3:
                self.reserve = 200
                self.wait_ms = 90
            elif self.clean >= 2:
                self.reserve = START_MS
                self.wait_ms = MAX_WAIT_MS
            self.last_stalls = stalls
            self.timer = asyncio.get_running_loop().call_later(
                self.wait_ms / 1000, self._release
            )
        self.pending.extend(packet)
        if len(self.pending) >= self.reserve * BYTES_PER_MS:
            self._release()

    def _release(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.pending:
            self.metrics["startup_buffer_ms"] = round(
                (perf_counter() - self.started) * 1000
            )
            if self.bridge is not None and self.transcript_at is not None:
                self.bridge.previous_audio_ms = min(
                    300000, round((perf_counter() - self.transcript_at) * 1000)
                )
            self._decode(bytes(self.pending))
            self.pending.clear()
            self.streaming = True

    def _decode(self, packet):
        # Keep interpolation state across WebSocket messages, including odd lengths.
        pcm, self.rate_state = audioop.ratecv(
            audioop.ulaw2lin(packet, 2), 2, 1, PHONE_RATE, RATE, self.rate_state
        )
        self.out.feed(pcm)

    def reset(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        self.pending.clear()
        self.streaming = False
        self.rate_state = None
        self.started = self.last = self.transcript_at = None

    def finish(self):
        self._release()
        if self.streaming:
            self.clean += 1
        self.out.finish()
        self.reset()

    def interrupt(self):
        self.reset()
        self.out.interrupt()
