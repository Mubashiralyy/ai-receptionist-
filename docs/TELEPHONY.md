# Inbound telephone setup

## Existing project

The API and worker run on the laptop. Keep it awake with internet access and PostgreSQL running. The worker opens an outbound LiveKit connection. No firewall exception, tunnel, Docker instance or paid hosted deployment is needed for this setup.

| LiveKit field | Value |
| --- | --- |
| Rule name | MediCare reception |
| Rule type | Individual room for each call |
| Room prefix | medicare- |
| Random suffix | Enabled |
| Agent name | medicare |
| Deployment | production (default) |
| Restart policy | Restart on failure (default) |
| Dispatch metadata | Leave empty |
| Caller identity | Hide phone number where supported |

The rule was created through the SIP API. Keep one agent assignment. In [LiveKit Cloud](https://cloud.livekit.io), open **Telephony → Phone Numbers** in the same project. Use **⋮ → Assign dispatch rule → MediCare reception** for the existing free US local number. Verify the row shows that rule. Do not rent or replace any number. Leave any billing prompt alone. An individual room per call is essential since the worker closes that room after a completed dialogue. A separate Cloud management session is required to manage number assignments. Never paste session tokens into chat.

[LiveKit phone-number instructions](https://docs.livekit.io/telephony/start/phone-numbers/) describe the assignment menu. [Agent dispatch documentation](https://docs.livekit.io/agents/server/agent-dispatch/) explains how agent names and the default production deployment are matched.

## Start after a reboot

Start the API from the [README](../README.md). From the repository root, run these in a separate PowerShell window.

```powershell
.\.venv-voice\Scripts\python.exe -m voice_agent.check
.\.venv-voice\Scripts\python.exe -m voice_agent.dispatch
.\.venv-voice\Scripts\python.exe -m voice_agent.worker start
```

The first two commands only inspect configuration. Check for successful registration. Do not launch a duplicate worker while one is already running. Stop the local worker with Ctrl+C in its terminal. The SIP API may omit managed-number associations from its count. Confirm assignment on the Phone Numbers page. Do not use the provisioning flag on an already configured project. The optional `--create` action only creates the rule on a project with no existing rules or inbound trunks.

For a new checkout only, set up the separate environment before running the commands above.

```powershell
python -m venv .venv-voice
.\.venv-voice\Scripts\python.exe -m pip install -r voice_agent/requirements.lock
New-Item -ItemType Directory -Force .local/voices
.\.venv-voice\Scripts\python.exe -m piper.download_voices --download-dir .local/voices en_US-lessac-low
if (-not (Test-Path voice_agent/.env)) { Copy-Item voice_agent/voice.example voice_agent/.env }
```

In voice_agent/.env set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET and GROQ_API_KEY locally. Leave VOICE_SECRET empty to use the generated root secret. The worker loads only this shared secret from the root configuration. It calls FastAPI through loopback. The SIP secret has no access to administrative APIs. Keep keys private. Groq speech transcription requires a free account with quota remaining.

### Conversation settings

The backend reads `GROQ_REPLIES` at startup. Set it to `true` to generate conversational wording. It uses the backend's `GROQ_API_KEY` if set, otherwise it reads just that key from the voice configuration. The default `GROQ_MODEL` is `openai/gpt-oss-20b`. Check your free account allowance before use. Keep credentials in the local configuration only.

The speech service receives telephone audio. For conversational wording the backend sends fixed instructions, a limited topic and the previous prompt type. It never sends raw transcripts, booking details, patient identifiers or database answers to the text generation endpoint. The generated line cannot choose operations. It must pass a length, format and content check. A provider error, timeout, quota response or invalid line uses local wording. Speech recognition still requires the separate Whisper service. Test mode disables external generation.

To inspect a call, ask “How are you?” followed by “Book an appointment with Dr Malik next Monday”. Ask “How much does it cost?” before choosing a slot. Check the preserved appointment step in the voice console and say “start over” to discard the request. Use only synthetic details.

## Acceptance test

Check [costs](PROVIDER_COSTS.md) first. Use an ordinary mobile phone only if the carrier confirms there is no extra charge to dial the number. Use fictional data. Never put an emergency test call through to an emergency service.

1. Call the assigned number. Confirm that the greeting is audible and identifies itself as automated. Verify the worker received a SIP participant.
2. Ask about opening hours, then say “Book with Dr Malik next Monday”. Select “first”. Say a fictional full name, Pakistani mobile digits and a birth date with year. Pause after each answer. Correct errors by saying “start over”. Say “yes” only after hearing the correct time and doctor.
3. Record the returned reference privately. Verify the new appointment source is **AI telephone** and **Call history** shows **Telephone**, the transcript and the actual outcome. If a connection drops before the reply, check the dashboard before retrying.
4. On separate calls, exercise a reschedule and cancellation with the fictional booking reference, phone and birth date. Staff can review escalations and messages in Call history. There is no staffed live transfer or dispatch service.
5. Record time, outcome and any failure in PROGRESS.md without phone numbers, secrets or private transcripts. A registered worker, mock test or browser screenshot alone does not verify public calling.

### Monitor locally

From the project root, use the following in a separate terminal before calling. It checks local API and worker health and shows the last telephone outcome without names, numbers or transcript text. Omit the watch option for a single check.

```powershell
.\.venv\Scripts\python.exe -m scripts.call_status --watch 180
```

### Check telephone playback

The phone worker waits for a subscriber on a single outgoing LiveKit microphone track. It sends 16 kHz mono Piper audio in 20 ms frames with a 360 ms queue. The track requests redundant encoding and keeps discontinuous transmission off. The worker protects the start of the greeting and fades out during an interruption. During replies, short acknowledgements wait their turn. Isolated fillers and repeated hellos during the greeting can be ignored. Clear new requests can still interrupt. The clinic saves each reply before playback.

The monitor also shows the latest local audio snapshot, timestamped in UTC independently of the call history. Check that the time matches your test. The worker overwrites `.local/phone-audio.json` with the latest stage and counters. It stores no audio, names, phone numbers, transcript text or error messages there.

- If the stage stays at `waiting_for_subscription`, check whether the SIP participant subscribed to the worker's audio track in the LiveKit room.
- A `synthesizing` error means Piper could not produce usable samples. Check its local voice model. A `playing` error means the worker could not feed or drain the track.
- Check the completed and interrupted counts, queued audio duration and outgoing RTP packet count. The counters update after each reply. A positive packet count shows media leaving the worker. Only the caller can verify audible telephone playback. If speech is still silent, compare these numbers with the SIP participant's received audio in LiveKit. An unknown packet count means statistics were unavailable.
- For choppy sound, compare the longest gap between audio frames sent to the local buffer with the 360 ms buffer size. A gap longer than this can exhaust the buffer. Check the separate reported loss and jitter figures for the worker's connection to LiveKit. A question mark means no measurement was available. These figures do not cover the carrier or handset.
- The backend and Piper timings cover the most recent reply. They exclude speech recognition and telephone network delays. The ignored overlap counter counts filtered fragments. The interrupted counter counts intentional early stops.

## Failure checks

No answer usually requires checking the number assignment, matching project, worker registration and quota. Check service readiness at http://127.0.0.1:8000/api/health and the LiveKit worker health endpoint on 127.0.0.1:8081. If the greeting plays but no words appear for the caller, check Groq transcription quota and microphone input. The recogniser is configured for English. Prefer short turns, ordinal choices and clearly separated digits. The script ends idle calls after 75 seconds. The worker is configured for one call at a time. Caller verification by knowledge of three fields is insufficient for real patient data. Do not connect a real clinical workflow.
