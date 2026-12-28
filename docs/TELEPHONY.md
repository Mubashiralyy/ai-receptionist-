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

In `voice_agent/.env`, set the LiveKit URL, API key and API secret locally. Leave `VOICE_SECRET` empty to use the generated root secret. The worker reaches the clinic API through loopback. The shared secret has no access to administrative APIs.

### Deepgram Voice Agent

On the clinic PC, double-click **Set up Deepgram.cmd** and enter your private Deepgram key in the masked prompt. The script saves the key locally and selects `PHONE_PROVIDER=deepgram`. The updated worker reads this selection again at dispatch. Keep the existing LiveKit number and the single `medicare` agent assignment. Revoke any key exposed in a chat or screenshot and replace it locally. Never commit the private configuration. The check command reports authentication status. Review remaining credit and billing settings in the provider console yourself before taking calls.

LiveKit carries the phone audio. The worker opens a [Deepgram Voice Agent session](https://developers.deepgram.com/docs/voice-agent-message-flow) with multilingual recognition and an English voice. If the multilingual settings are rejected before audio starts, the worker retries with the English listener. The LLM steers the dialogue by selecting a route using [client-side function calling](https://developers.deepgram.com/docs/voice-agents-function-calling). It can write conversational responses and ask for the next missing field. The tool accepts only the route. The clinic uses observed speech, verifies availability, and requires explicit confirmation for each change. The local classifier remains available when routing is unclear or the tool is missing.

The greeting names the clinic and offers assistance. It does not announce transcription. The system still stores call transcripts. Explain transcription before users join the call. A call keeps the partial phone number and any outstanding visits in its own state. It never indexes numbers for retrieval. Dedicated mobile inputs and number readbacks are masked in new server transcripts. Other free speech and booking details can still contain personal information.

A caller may ask “Can you hear me?” mid-booking, pause, or request a repeat. Connection checks preserve the pending question. A second “Hello?” during scheduling checks the audio before asking for a date again. A yes or no to that check cannot change an appointment. An answer containing a new request still goes through the normal routing and safety checks. On the next turn or hangup, the phone worker attaches generated wording to the previous conversational entry in **Call history**. A transcript records proposed speech and cannot prove reception by the handset.

Deepgram and its managed processing services receive caller audio and clinic replies, which may contain information spoken during the call. Use fictional information only. Deepgram phone mode skips Groq. If the connection fails, the worker tries to play a fixed local Piper notice before closing the call. Check the appointment list before retrying any interrupted confirmation.

### Browser wording and optional legacy phone mode

Set `PHONE_PROVIDER=groq` and provide the local Groq key to switch future telephone sessions to the earlier Whisper and Piper pipeline. Keep the local Piper voice installed. The backend reads `GROQ_REPLIES` at startup. Set it to `true` to generate conversational wording. It uses the backend's `GROQ_API_KEY` if set, otherwise it reads just that key from the voice configuration. The default `GROQ_MODEL` is `openai/gpt-oss-20b`. Check your free account allowance before use. Keep credentials in the local configuration only. The Groq intent fallback (on by default when a key exists; set `GROQ_INTENT_FALLBACK=false` to disable) allows one unclear caller utterance (no digits or personal details) to be labelled by Groq when the local classifier is unsure; it never authorizes an appointment change.

In legacy mode the Whisper service receives telephone audio. For conversational wording the backend sends fixed instructions, a limited topic and the previous prompt type. It never sends raw transcripts, booking details, patient identifiers or database answers to the text generation endpoint. The generated line cannot choose operations. It must pass a length, format and content check. A provider error, timeout, quota response or invalid line uses local wording. Browser calls use the browser's recognition and playback facilities. Test mode disables external generation.

To inspect a call, ask “How are you?” followed by “Book an appointment with Dr Malik next Monday”. Ask “How much does it cost?” before choosing a slot. Check the preserved appointment step in the voice console and say “start over” to discard the request. Use only synthetic details.

## Acceptance test

Check [costs](PROVIDER_COSTS.md) first. Use an ordinary mobile phone only if the carrier confirms there is no extra charge to dial the number. Use fictional data. Never put an emergency test call through to an emergency service.

1. Call the assigned number. Check that the greeting names MediCare Multispecialty Clinic and asks how it can help. Verify that the worker received a SIP participant.
2. Ask about opening hours, then ask for two appointments for two children. Give the first child's reason, choose a day and select a real opening by saying the time in words. Give a fictional name (one name is enough), a mobile number in several parts and age in years. Correct a fragment by saying “sorry” and the corrected beginning, or say “change the last two digits to …”. Confirm only after checking the readback. The next patient starts with empty identity fields. “Same number” reuses the previous confirmed number within the same call.
3. Record the returned reference privately. Verify the new appointment source is **AI telephone** and **Call history** shows **Telephone**, the transcript and the actual outcome. If a connection drops before the reply, check the dashboard before retrying.
4. Check that a single booking leaves the line open without suggesting more visits. Ask for another appointment, then stop that request and verify that the first booking is unchanged. To change an age-only visit later, use the nine-digit reference, registered phone and the exact name used to book. Older appointments with a birth date still require it for changes. Staff can review messages and escalations. There is no staffed live transfer or dispatch service.
5. Record time, outcome and any failure in PROGRESS.md without phone numbers, secrets or private transcripts. A registered worker, mock test or browser screenshot alone does not verify public calling.

### Monitor locally

From the project root, use the following in a separate terminal before calling. It checks local API and worker health and shows the last telephone outcome without names, numbers or transcript text. Omit the watch option for a single check.

```powershell
.\.venv\Scripts\python.exe -m scripts.call_status --watch 180
```

### Check telephone playback

The worker waits for a subscriber on a single LiveKit microphone track. For Deepgram calls, it sends and receives [8 kHz G.711 μ-law](https://developers.deepgram.com/docs/migrating-from-retell-to-deepgram) on the provider connection. The encoded payload is 64 kb/s per direction, compared with 256 kb/s for 16 kHz linear PCM. Use the project's Python 3.12 voice environment for the native audioop codec. The worker decodes continuous audio into 16 kHz mono frames for LiveKit, preserving sample conversion state across chunks. It queues 20 ms frames with a 360 ms native queue. The track requests redundant encoding and keeps discontinuous transmission off.

At the start of each reply the worker collects up to 300 ms of speech, with a timer to release it after 160 ms of waiting. A complete short reply is released immediately. After a measured playback stall above 40 ms, later replies on that call can gather up to 800 ms of speech, with a 320 ms wait limit. Caller speech cancels pending audio and clears the native queue. Deepgram can answer standalone greetings and audio checks without a second model request. FastAPI still evaluates the caller transcript and the worker enforces the response policy. A transcript records the intended reply and cannot establish that the caller heard the answer.

The monitor also shows the latest local audio snapshot, timestamped in UTC independently of the call history. Check that the time matches your test. The worker overwrites `.local/phone-audio.json` with the latest stage and counters. It stores no audio, names, phone numbers, transcript text or error messages there.

- If the stage stays at `waiting_for_subscription`, check whether the SIP participant subscribed to the worker's audio track in the LiveKit room.
- A `connecting_deepgram` failure can indicate service access, network, settings or quota problems. Check the selected provider and authentication. A `synthesizing` error means Piper could not produce usable samples. Check its local voice model. A `playing` error means the worker could not feed or drain the track.
- Check the completed and interrupted counts, queued audio duration and outgoing RTP packet count. The counters update after each reply. A positive packet count shows media leaving the worker. Only the caller can verify audible telephone playback. If speech is still silent, compare these numbers with the SIP participant's received audio in LiveKit. An unknown packet count means statistics were unavailable.
- For choppy sound, check the longest provider gap and the estimated longest playback stall. A provider pause can be hidden by audio already queued. The stall estimate subtracts the remaining local queue duration. The longest feed gap measures the interval between frames sent to LiveKit. Jitter and loss reports cover the worker connection to LiveKit only. A question mark means the measurement is unavailable.
- For a delayed answer, compare the time from transcript receipt to the first approved audio with the initial buffer wait and backend duration. These measurements exclude the time spent waiting for the caller to finish, speech recognition before the transcript and delivery from LiveKit to the handset.
- The backend timing measures the last clinic request. With Deepgram, the worker can also use the local Piper voice when an approved answer stalls. “Local speech recoveries” counts those replies. The voice can sound different, and a stalled sentence may restart. The local voice does not replace network transcription or a disconnected call. The interrupted count tracks stops during playback. Network and handset delays require separate checks.

## Failure checks

If there is no answer, check the number assignment, project, worker registration and quota. Check http://127.0.0.1:8000/api/health and the LiveKit worker health endpoint on 127.0.0.1:8081. If the greeting plays but no words appear for the caller, check the microphone and the provider's access and quota. Deepgram sessions end after 120 seconds of caller inactivity. The worker handles one call at a time. Keep acceptance tests fictional. A reference and knowledge of patient details alone do not establish who is on the line.
