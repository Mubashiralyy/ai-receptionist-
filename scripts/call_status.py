"""Observe phone acceptance without printing phone numbers, transcripts or identity."""

import argparse
import json
from pathlib import Path
from time import monotonic, sleep
from urllib.request import urlopen

from backend.app.database import Session, one


def audio_status():
    path = Path(__file__).resolve().parents[1] / ".local/phone-audio.json"
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
        error = f" | Error {status['error']}" if status.get("error") else ""
        packets = status["rtp_packets"]
        return (
            f"Latest worker audio at {status['utc'][:19]} UTC | {status.get('provider', 'Piper')} | {status['stage']} | "
            f"{status['completed']} complete | {status['interrupted']} interrupted | "
            f"{status['audio_ms']} ms queued | Peak {status.get('peak', 'unknown')} | "
            f"RTP packets sent {packets if packets is not None else 'unknown'}{error} | "
            f"Local speech recoveries {status.get('local_recoveries', 0)} | "
            f"Longest feed gap {status.get('max_feed_gap_ms', '?')} ms | "
            f"Codec {status.get('audio_codec', 'unknown')} | "
            f"Transcript to first audio {status.get('reply_audio_ms', '?')} ms | "
            f"Initial wait {status.get('startup_buffer_ms', '?')} ms | "
            f"Longest provider gap {status.get('max_receive_gap_ms', '?')} ms | "
            f"Estimated longest playback stall {status.get('max_playout_stall_ms', '?')} ms | "
            f"Reported loss {status.get('packets_lost', '?')} packets | "
            f"Jitter {status.get('jitter_ms', '?')} ms | "
            f"Ignored overlaps {status.get('ignored_overlap', 0)} | "
            f"Backend {status.get('backend_ms', '?')} ms | "
            f"Local synthesis {status.get('synthesis_ms', 'n/a')} ms"
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "No worker audio snapshot available."


def inspect():
    with Session() as db:
        last = one(
            db,
            """
        SELECT started, updated, outcome, escalated, jsonb_array_length(transcript) AS transcript_lines,
          (SELECT count(*) FROM appointments WHERE call_id = c.id) AS bookings
        FROM calls c WHERE channel='Telephone' ORDER BY started DESC LIMIT 1
        """,
        )
        if not last:
            return "No telephone call recorded yet."
        return (
            f"Phone call at {last['started']:%Y-%m-%d %H:%M:%S} PKT | "
            f"{last['outcome']} | {last['transcript_lines']} transcript lines | "
            f"{last['bookings']} bookings | Escalated {last['escalated']}"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--watch", type=int, default=0, help="Observe for up to this many seconds"
    )
    args = p.parse_args()
    deadline = monotonic() + max(0, args.watch)
    for port, path in [(8000, "/api/health"), (8081, "/")]:
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=4) as r:
                print(f"Port {port} returned HTTP {r.status}", flush=True)
        except OSError:
            print(f"Local server {port} is unavailable.", flush=True)
    previous = None
    while True:
        event = inspect() + "\n" + audio_status()
        if event != previous:
            print(event, flush=True)
            previous = event
        if monotonic() >= deadline:
            break
        sleep(3)
