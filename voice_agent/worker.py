"""LiveKit inbound SIP adapter. All administrative decisions live in FastAPI."""

import asyncio
import os
import re
from pathlib import Path
from time import monotonic
from urllib.parse import urlparse

import httpx
from aiohttp import ClientError
from dotenv import dotenv_values, load_dotenv
from livekit import api, rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli, room_io
from livekit.plugins import groq, silero
from piper_tts import PiperVoice

from voice_agent.deepgram_agent import converse
from voice_agent.playback import PhoneAudio

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "voice_agent/.env", interpolate=False)
if not os.getenv("VOICE_SECRET"):
    os.environ["VOICE_SECRET"] = (
        dotenv_values(ROOT / ".env", interpolate=False).get("VOICE_SECRET") or ""
    )


def phone_config():
    # Read the private file at dispatch so a key change does not interrupt an active call.
    values = dotenv_values(ROOT / "voice_agent/.env", interpolate=False)
    key = values.get("DEEPGRAM_API_KEY") or os.getenv("DEEPGRAM_API_KEY")
    mode = (
        values.get("PHONE_PROVIDER")
        or os.getenv("PHONE_PROVIDER")
        or ("deepgram" if key else "groq")
    )
    if mode not in {"groq", "deepgram"} or (mode == "deepgram" and not key):
        raise ValueError("Check telephone provider settings.")
    return mode, key


def local_voice():
    model = os.getenv("PIPER_MODEL") or ".local/voices/en_US-lessac-low.onnx"
    return PiperVoice.load(str(ROOT / model))


def prepare_audio(proc):
    if phone_config()[0] == "deepgram":
        try:
            proc.userdata["voice"] = local_voice()
        except Exception:  # noqa: BLE001 - optional native voice must not prevent dispatch
            proc.userdata["voice"] = None
        return
    proc.userdata["voice"] = local_voice()
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=0.14,
        activation_threshold=0.60,
        prefix_padding_duration=0.35,
    )


def call_load(worker):
    # A single call consumes this laptop's configured capacity.
    return 1.0 if worker.active_jobs else 0.0


server = AgentServer(
    host="127.0.0.1", num_idle_processes=1, setup_fnc=prepare_audio, load_fnc=call_load
)


def inbound_number(caller):
    """Only use the remote SIP caller attribute, never the dialled clinic number."""
    attrs = getattr(caller, "attributes", None) or {}
    number = attrs.get("sip.phoneNumber", "").strip()
    if not re.fullmatch(r"\+?[0-9]{8,15}", number):
        return None
    if number.lstrip("+") == attrs.get("sip.trunkPhoneNumber","").lstrip("+"):
        return None
    return number


class Reception:
    def __init__(self, client, caller=None):
        self.caller = caller
        self.client = client
        self.state = {}
        self.previous_wording = None
        self.previous_audio_ms = None

    async def submit(self, text=None, *, route=None):
        path = "/api/calls"
        payload = None
        if text is not None:
            path += "/" + self.state["id"]
            payload = {"text": text, "turn": self.state["turn"]}
            if number := inbound_number(self.caller):
                payload["incoming_number"] = number
            if route:
                payload["route"] = route
            if self.previous_audio_ms is not None:
                payload["previous_audio_ms"] = self.previous_audio_ms
            if self.previous_wording:
                payload["previous_wording"] = self.previous_wording
        response = await self.client.post(path, json=payload)
        response.raise_for_status()
        self.state = response.json()
        self.previous_wording = None
        self.previous_audio_ms = None
        return self.state["reply"]


# Only filter isolated fillers during playback. Never discard short instructions,
# confirmations, names or numbers based on transcript length alone.
FILLERS = {
    "",
    "um",
    "uh",
    "hmm",
    "mhm",
    "mm hmm",
    "ah",
    "you",
    "thank you for watching",
    "thanks for watching",
}
GREETINGS = {"hi", "hello", "hey", "hello hello"}
ACKNOWLEDGEMENTS = {"thanks", "thank you", "ok", "okay"}


def overlap_action(text, *, greeting):
    phrase = re.sub(r"[^\w]+", " ", text.casefold()).strip()
    if phrase in FILLERS or (greeting and phrase in GREETINGS):
        return "ignore"
    if phrase in ACKNOWLEDGEMENTS or phrase in GREETINGS:
        return "wait"
    return "interrupt"


async def run_deepgram(ctx, caller, bridge, audio, key):
    try:
        await audio.connect(ctx.room)
        await converse(caller, bridge, audio, key)
        await asyncio.sleep(0.3)
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - never expose provider error bodies or call content
        stage = audio.stage
        try:
            audio.source.clear_queue()
            if stage not in {"publishing", "waiting_for_subscription"}:
                # A fixed offline message avoids sending caller audio to another service.
                if not audio.voice:
                    audio.voice = await asyncio.to_thread(local_voice)
                await audio.play(
                    "The phone assistant has stopped. Please check with reception before retrying an appointment."
                )
        except Exception as fallback:  # noqa: BLE001 - the caller may already have disconnected
            audio.metrics["offline_notice_error"] = type(fallback).__name__
        finally:
            audio.status(stage, error)
    finally:
        if not asyncio.current_task().cancelling():
            try:
                await ctx.api.room.delete_room(
                    api.DeleteRoomRequest(room=ctx.room.name)
                )
            except (api.TwirpError, ClientError, TimeoutError):
                ctx.shutdown(reason="Call finished")


@server.rtc_session(agent_name="medicare")
async def entry(ctx: JobContext):
    await ctx.connect()
    caller = await ctx.wait_for_participant()
    if caller.kind != rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
        ctx.shutdown(reason="SIP only")
        return
    base = os.getenv("CLINIC_API", "http://127.0.0.1:8000")
    if urlparse(base).hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use a loopback API.")
    provider, key = phone_config()
    client = httpx.AsyncClient(
        base_url=base,
        headers={
            "X-Clinic": "1",
            "X-Voice-Key": os.environ["VOICE_SECRET"],
            "X-Phone-Provider": provider,
        },
        timeout=12,
    )
    bridge = Reception(client, caller)
    audio = PhoneAudio(ctx.proc.userdata.get("voice"))
    if provider == "deepgram":
        task = asyncio.create_task(run_deepgram(ctx, caller, bridge, audio, key))
    else:
        if not audio.voice:
            await asyncio.to_thread(prepare_audio, ctx.proc)
            audio.voice = ctx.proc.userdata["voice"]
        task = await start_legacy(ctx, caller, bridge, audio)

    async def cleanup():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await audio.close()
        try:
            if bridge.state and not bridge.state.get("done"):
                await bridge.submit("end call")
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        finally:
            await client.aclose()

    ctx.add_shutdown_callback(cleanup)


async def start_legacy(ctx, caller, bridge, audio):
    session = AgentSession(
        stt=groq.STT(model="whisper-large-v3-turbo", language="en"),
        vad=ctx.proc.userdata["vad"],
    )
    queue = asyncio.Queue()
    interrupt = asyncio.Event()
    greeting = True

    @session.on("user_input_transcribed")
    def on_input(event):
        if not event.is_final or not event.transcript.strip():
            return
        if audio.stage in {"waiting_for_clinic", "synthesizing", "playing"}:
            action = overlap_action(event.transcript, greeting=greeting)
            if action == "ignore":
                audio.metrics["ignored_overlap"] += 1
                return
            if action == "interrupt":
                interrupt.set()
        queue.put_nowait(event.transcript)

    async def listen():
        nonlocal greeting
        try:
            await audio.connect(ctx.room)
            while not bridge.state.get("done"):
                greeting = not bridge.state
                try:
                    text = (
                        None
                        if greeting
                        else await asyncio.wait_for(queue.get(), timeout=75)
                    )
                except TimeoutError:
                    text = "end call"
                # Only new speech may interrupt the reply to this turn.
                interrupt.clear()
                audio.status("waiting_for_clinic")
                try:
                    start = monotonic()
                    reply = await bridge.submit(text)
                    audio.metrics["backend_ms"] = round((monotonic() - start) * 1000)
                except (httpx.HTTPError, ValueError, KeyError):
                    await audio.play(
                        "The clinic service is unavailable. I cannot verify any changes. "
                        "For emergencies contact local emergency services immediately."
                    )
                    break

                await audio.play(
                    reply,
                    greeting=greeting,
                    interrupt=None if bridge.state.get("done") else interrupt.is_set,
                )
            # Give the SIP bridge time to deliver the last buffered packet.
            await asyncio.sleep(0.3)
        except asyncio.CancelledError:
            if audio.stage != "ready":
                audio.status("disconnected_while_" + audio.stage)
            raise
        except Exception as exc:  # noqa: BLE001 - SDK audio calls can raise plain Exception.
            audio.status(audio.stage, exc)
        try:
            await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
        except (api.TwirpError, ClientError, TimeoutError):
            ctx.shutdown(reason="Could not close phone room")

    # LiveKit handles microphone input only. Publish exactly one outgoing track.
    await session.start(
        room=ctx.room,
        agent=Agent(instructions="Phone transcription only."),
        room_options=room_io.RoomOptions(
            audio_output=False,
            text_output=False,
            text_input=False,
            participant_identity=caller.identity,
        ),
    )
    return asyncio.create_task(listen())


if __name__ == "__main__":
    missing = [
        k
        for k in (
            "LIVEKIT_URL",
            "LIVEKIT_API_KEY",
            "LIVEKIT_API_SECRET",
            "DEEPGRAM_API_KEY" if phone_config()[0] == "deepgram" else "GROQ_API_KEY",
            "VOICE_SECRET",
        )
        if not os.getenv(k)
    ]
    if missing:
        raise SystemExit("Missing voice configuration: " + ", ".join(missing))
    cli.run_app(server)
