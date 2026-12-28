# Call quality and model evaluation

## Using the receptionist

Open the public clinic page, choose **Talk in browser**, allow microphone access, and choose English or Urdu. Say a short sentence after the listening indicator appears. **Speak now** cuts off the current reply. **Pause mic** leaves the call open for typing. Speech recognition and available voices depend on the browser and operating system. If the device lacks an Urdu voice, use English for spoken replies. The phone voice speaks English. Urdu support covers common scheduling phrases. Names, medical language, and mixed speech can still be misheard. Verify names, dates, and times before confirmation.

A guest call refreshes its own access cookie with each accepted turn. After 28 minutes without an input the page warns the caller. After another minute it ends the call. The API expires inactive browser calls after 30 minutes. Staff sign-in still has its own expiry. Keep the tab in the foreground for voice input. If the browser loses the network during a change, check the last response or ask reception to verify the booking before retrying. A timed-out booking is never automatically replayed.

The browser uses the Web Speech API. Before starting a call with headphones, select **Interrupt by voice** to ask a question while a reply is playing. It recognizes conversational interruptions, ignores likely echoes and leaves confirmations and data entry to normal listening turns. Recognition during playback is device dependent. **Speak now** remains available even when the browser cannot listen during playback.

For English browser calls, Groq can interpret general questions using a filtered vocabulary and brief context about whether a clinician was discussed. Recognized small talk can also use a fixed topic description. The language service does not receive the saved draft, stored patient records or complete transcript. Filtered words can still reflect what the caller said. The browser gives a local reply if these requests are rejected, unavailable or slow. The time limits are 850 ms for a social topic and 1.15 seconds for a general question. Typed requests can also use optional wording for routine prompts.

Counts come from active doctors and alternatives are checked against the current specialty. Asking about another doctor does not book a visit. If the department has no other active doctors, the caller can leave a message for staff. The LiveKit phone worker uses Deepgram multilingual recognition with English voice output. The clinic API checks safety and verifies each appointment change. Only the booking workflow can write a verified appointment after confirmation.

To check continuity, use fictional details. Pick a time, give a single name, then ask about the clinic location instead of giving the mobile number. Say “Let's get back to my appointment.” The receptionist should continue with the mobile number. Pause again after four digits and ask a question. On resuming it should recognize the partial number. The final confirmation must identify the intended patient and time. A draft does not reserve a time. The booking workflow checks the opening again on confirmation. Explicitly stopping discards the pending request and leaves earlier bookings unchanged.

For a synthetic phone correction, start with “four five”, then say “it's zero three before four five”. Check that the first four digits are read back in order. Ask for directions, finish the remaining digits and check the complete number before confirming. If two General Medicine doctors have openings, check the second doctor's name and time in the final readback. A single requested clinician or a narrow time window may give just one option.

## Reading the dashboard

**Call performance** refreshes open session counts every five seconds. Open sessions are inferred from activity, so a disconnected session can appear until its timeout. Other figures use the dashboard date range in Pakistan time and refresh every 30 seconds. The CSV contains counts, timings and topic codes only.

- Task completion measures closed or timed-out calls ending in an appointment action or a recorded message. It excludes information-only calls from the numerator. The rate does not measure whether all callers got a satisfactory answer.
- Booking conversion counts new bookings across the same closed calls.
- Backend processing covers routing and response generation before the final database write. Phone audio covers transcript arrival through release of the first audio buffer. This sample is attached to the previous reply on the next turn. Missing audio observations and historical uninstrumented messages are excluded.
- Check both averages and the 95th percentile. To investigate caller-perceived delay, separately time the end of speech to audible reply on a real inbound call. The carrier, speech detection and device playback add time outside the measured interval.

## Repeatable validation

Run commands in PowerShell from the repository root. Use Python 3.12. Keep these tests separate from service restarts.

```powershell
$env:CLINIC_TEST = '1'
.\.venv\Scripts\python.exe -m pytest -q backend/tests ml/tests
.\.venv-voice\Scripts\python.exe -m pytest -q voice_agent/tests
npm.cmd --prefix frontend run build
```

The browser checks use the isolated test API on port 8010 and Vite on port 5180. The test database must be medicare_test. The browser test simulates microphone events and advances a local clock. It does not assess real device recognition quality, battery use, or carrier audio. Never run training and interactive latency measurements at the same time on a memory-constrained PC.

## Reproducing the experiments

The active baseline comes from the existing v2 trainer. With its model in place, rebuild the separate study with the following commands. Only the optional encoder setup accesses a model host. Its pinned files and embedding cache stay in the ignored local directory.

```powershell
.\.venv\Scripts\python.exe -m ml.training.augment
.\.venv\Scripts\python.exe -m ml.training.compare
.\.venv\Scripts\python.exe -m pip install -r ml/training/requirements-experiments.txt
.\.venv\Scripts\python.exe -m ml.training.fetch_encoder
.\.venv\Scripts\python.exe -m ml.training.compare --bert
.\.venv\Scripts\python.exe -m ml.training.demand
```

The expanded study adds 9,800 synthetic training variations. It keeps 215 validation, 196 fresh test, and 140 historical test examples separate. Variants share templates and do not represent independent callers. The comparison uses macro F1 on validation and checks emergency recall. The optional encoder is frozen multilingual DistilBERT with a fitted logistic regression classifier. No comparison command promotes a new intent model.

For an independent evaluation, have a reviewer label new, de-identified requests before seeing predictions. Use the intent names in the ML laboratory and save a local UTF-8 CSV with text and label columns. Run the following command. Duplicate phrases and exact normalized matches against the study are rejected. Reviewers should also check for paraphrase overlap. No records are added to training.

```powershell
.\.venv\Scripts\python.exe -m ml.training.independent .local/reviewed.csv
```

The demand study uses 39,787 fictional appointment rows. It evaluates the original calendar model alongside alternatives with additional seasonal terms, five fixed dates from the [Pakistan holiday calendar](https://pk.usembassy.gov/holiday-calendar/), and the four preceding matching weekdays. The dates are features only. The schedule determines whether the clinic is open. Rolling evaluation uses only counts known at least seven days before each target. Department-level counts during live forecasting remain local. The selected model minimizes validation mean absolute error. The ML laboratory also shows a separate history-based comparison and the source data.
