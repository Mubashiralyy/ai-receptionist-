# Progress

## 28 December 2026 · Full conversational improvement round

- Complaints and angry callers: apology and de-escalation first, then an
  offer to save a message for staff (the complaint itself is saved for
  review) or help with an appointment. Mid-booking complaints answer and
  resume the exact step. Deepgram phone routing gained a complaint route.
- Everyday questions now all have a path: insurance/sehat card, payment
  options, lab report collection, wheelchair access, what to bring and
  pharmacy answer from verified FAQs when present and otherwise say so
  honestly with a staff-message next step; no policy is invented.
- Symptom descriptions get empathy, the matching department and an offer
  to check times. Diagnosis/medicine requests get a warm refusal with an
  appointment or staff-message next step. Emergency rules still run first;
  no diagnosis, medicine or dosage is ever given.
- Corrections: "parso" means day after tomorrow, and "nahi kal nahi
  parso" at confirmation changes the day while keeping name, number, age
  and doctor. Closing summary now reads back doctor, day/time, fee,
  reference, arrival and reports guidance, then offers anything else.
- Learning loop: low-confidence turns (no digits/personal details) are
  logged to the ML laboratory predictions review queue, so real phrasings
  that confused the model can become training examples after staff review.
- ML corpus expanded with messy real-conversation seeds (complaints,
  insurance, reports, symptoms, corrections, vague follow-ups) in English
  and Roman Urdu: 7,682 labeled examples (6,099 train, 947 validation,
  496 held-out test, 140 historical test), overlap screen clean, synthetic
  disclosure unchanged. Held-out test accuracy 87.9%, macro F1 87.8%.
  Retrain with train_v4 (README step 3) after pulling.
- New stubbed tests in backend/tests/test_conversation_round.py (15
  passed locally) cover complaints, angry caller, insurance/reports/
  payment/accessibility, symptom empathy, medicine refusal, day
  correction and closing summary. Full suite still needs medicare_test
  on the laptop; real handset audio remains unverified.

## 28 December 2026 · Check existing appointment, forgotten reference, menu

- "Check my previous appointment" / "meri appointment kab hai" and similar
  English, Roman Urdu and mixed phrasings now start a check flow that reads
  back the verified doctor, specialty, date/time, status and fee, then
  offers reschedule, cancel or anything else. Past/cancelled/completed
  visits say so and offer a new booking.
- Check/reschedule/cancel no longer ask the caller to dictate a mobile
  number. Reference plus patient name verifies a visit; "reference yaad
  nahi / I don't remember" (or giving a name instead) switches to a
  name-and-age lookup, listing matches for the caller to pick. Generic
  failure message with alternatives (retry reference, name and age, staff
  message, new booking); no request repeats in a loop.
- Vague openings ("mujhe kuch poochna hai") and unclear turns get a short
  spoken menu (book, check, reschedule, cancel, fees/timings) selectable by
  word or number. "Doctor se milna hai" / "checkup karwana hai", short
  follow-ups ("aur fees?", "kal ho sakta hai?", "shaam ko?", "dusra
  doctor?") route into the right flow.
- Understanding layer: new check_appointment intent (15 labels) with 316
  new synthetic training/validation examples and 20 held-out test examples
  (corpus 6,858; overlap screen clean). Retrain with train_v4 (README
  step 3) before judging lab numbers. When ML is unsure, the Groq
  interpretation may also return validated specialty/period/day hints;
  digits and personal details are still never sent, rule vetoes and
  safety/emergency rules still run first, and FastAPI remains the only
  executor. Deepgram phone routing gained check_appointment and menu
  routes. Phone booking caller-ID offer (last-four confirmation, manual
  entry on no) is covered by tests.
- New stubbed tests in backend/tests/test_check_appointment.py cover the
  check phrasings, forgotten-reference scenario in English and Roman
  Urdu, multiple matches, past visit, menu choices and caller-ID paths.
  Full suite still needs medicare_test on the laptop; real handset audio
  remains unverified.

## 28 December 2026 · Number capture, natural flow, lag and dynamic ML laboratory

- Mobile capture: Roman Urdu digit words do (2) and chhe (6) were missing
  and silently dropped digits; now complete, with common mishearings
  (for/too/ate/tree/sex) accepted only next to real digits. A number whose
  opening zero three was dropped by recognition (9 digits, or 10 starting
  with 3) is completed instead of rejected, and the booking recap reads it
  back, noting the added prefix, before explicit consent. Roman Urdu
  corrections ("nahi aakhir mein saat hai") work. One digit too many now
  reads back the ending and asks yes/no instead of wiping the number.
  Repeated starts and repeated last groups no longer double up.
- Natural flow: shorter varied acknowledgements in the Deepgram and browser
  wording prompts, Roman Urdu mixing understood with simple English replies,
  warmer mobile-number prompt. Groq intent fallback is now on by default
  when a key exists (still only for unclear turns, never digits or personal
  details; disable with GROQ_INTENT_FALLBACK=false).
- Lag: Deepgram listen keyterms bias recognition toward "zero three" and
  clinic words, with settings fallback if rejected. Roman Urdu number
  fragments and corrections now skip the LLM routing round trip like English
  digit fragments already did.
- ML laboratory: both tabs show live training facts from the backend report
  (labeled examples with train/validation/test split, macro F1, prediction
  alternatives; demand rows, split days and held-out MAE/RMSE/R2) with
  synthetic-data disclosure and local retrain commands under details.
- 12 phone-capture tests, intent-fallback tests and Deepgram unit tests
  passed in a stubbed offline run (33 passed; 2 voice tests need the real
  LiveKit library). Full suite still needs medicare_test on the laptop.
  Real handset playback remains unverified; a fresh inbound test call is
  needed after pulling.

## 28 December 2026 · Laptop version merged with natural-conversation improvements

- The laptop version (concierge routing, spoken-number recovery, speech
  recovery, reports, age instead of date of birth) is the base. Merged in:
  optional Groq intent fallback for unclear requests only (off by default,
  `GROQ_INTENT_FALLBACK=true`, never sent digits or personal details),
  concrete choices after two unclear turns instead of repeating the same
  clarifying question, silence budget restarting when the agent finishes
  speaking, browser-call next-step note, and copy-paste run commands at the
  top of README.
- No secret files were tracked in either version. Real handset playback is
  still unverified; it needs a fresh inbound test call after pulling.

## 28 December 2026 · Mobile call recovery, spoken numbers and General Medicine choices

- Reviewed the most recent telephone and browser transcripts and local timing records. No audio recording was available. The phone session had eight interrupted replies, a 4.9 second estimated playback stall and a transcript-to-audio wait of almost 11 seconds. The browser accepted an unrelated phrase as a patient name. Phone input is masked in the saved transcript, so the missing prefix was reproduced with fictional numbers.
- Both channels now offer times from two General Medicine doctors when both have matching availability. A name, ordinal or offered time selects the corresponding clinician. If a different requested time is shared, the next choice keeps that time. Explicit doctor requests stay with the selected clinician. Repeated day choices, later times and qualification questions keep the draft.
- Shorter prompts allow a single name and filter obvious non-answers. Mobile corrections can insert an explicitly stated prefix before an anchor, retain the rest across side questions and mask partial readbacks. The complete number is read back before explicit consent. The browser reopens its microphone as speech ends and splits long replies at sentence boundaries where possible.
- The telephone worker preloads the optional local Piper voice. It can speak a clinic reply when the provider is late or stalls after buffered speech drains. It ignores late duplicate audio for that turn. A timeout cannot authorize a booking. The local fallback may change the voice or restart a stalled sentence. Transcription still requires a working connection.
- Passed 129 backend and ML tests and 51 voice tests. Database integration used only medicare_test. Synthetic Edge voice and staff checks passed, including the missing prefix and a side question. The frontend build and Ruff checks passed. An offline simulated silent connection using the installed voice produced 3.34 seconds of audio with first output after about 2.36 seconds. No new training examples or live appointments were added.
- With no current calls, restarted the local API and phone worker. LiveKit registration and HTTP checks on ports 5173, 8000 and 8081 succeeded. A new inbound handset call is still needed to verify speech, mobile recognition and playback over the network.

## 28 December 2026 · Doctor questions and simpler ML laboratory

- Reviewed the newest browser transcript, which had 15 local replies after the greeting. No audio recording was available. Reproduced the conversational problems with fictional requests in the test database. No call was added to a training dataset.
- Added a read-only language step to English browser calls. Groq can interpret filtered public questions and respond to general conversation. The clinic checks roster facts, specialty, service listings and openings. A bounded wait and local handling cover slow or invalid responses. The browser notice and call quality notes describe the filtered wording. No new provider, deployment or model training was required.
- Follow-ups about clinician counts, a sole specialist and alternatives now use live active records. The assistant can offer another clinician in the same department or take a message for staff. A switch preserves details already supplied, including partial mobile digits. Appointment changes still require individual confirmation.
- Simplified both ML laboratory tabs. Intent classification keeps headline results, dataset browsing, testing and optional prediction history with reviews. Appointment demand keeps seven-day forecasts, booked counts, peak day, test error, daily and department views and dataset download. Experiment comparisons and diagnostic tables were removed from the screens. Underlying data and evaluation files are intact.
- Verified 117 backend and ML tests with integration isolated to medicare_test, 44 isolated voice tests, a production React build, browser workflows and synthetic voice events. Inspected both updated lab screens. Disabled the temporary QA login and stopped the two QA servers. Three generic synthetic prompts to the configured Groq service were correctly classified in 591, 350 and 366 ms. These timings exclude speech recognition and playback. No inbound telephone or physical microphone test was made.

## 28 December 2026 · Conversation interruptions and resuming a visit

- Reviewed a recent browser transcript. The local worker stores playback statistics, not call audio. No patient transcript, patient audio or patient record was copied into model training data.
- The clinic handles requests to stop, talk to someone, repeat times or recall a supplied name before treating an utterance as a booking field. Repeated unrecognized time choices pause scheduling. The staff option takes a message and does not perform a live transfer.
- During one call, a pending booking can resume at the missing field after social conversation, clinic information or a detour to the staff message prompt. Name, selected time and partial mobile digits stay with the correct draft. Resuming at confirmation repeats the details. A separate affirmative turn and a fresh availability check are required. Stopping the current request does not undo earlier bookings.
- Browser voice supports optional interruption during playback with headphones. The existing Speak now button remains available. The browser checks for question or interruption cues and ignores likely echo and overlapping confirmation. Generic English small talk can use Groq with fixed descriptions, a reusable connection and an 850 ms response deadline. The clinic retains control over all appointment writes. The existing telephone worker and both trained models are unchanged.
- The configured Groq service returned validated replies to synthetic generic prompts, including two measured at 663 and 478 ms. The first cold probe took 1,735 ms. A different candidate model returned HTTP 404 and was not enabled. These are individual HTTP timings, not end-to-end call latency.
- Checked 112 backend and ML tests with integration confined to medicare_test, 44 isolated voice tests, the production React build, Edge staff workflows and a synthetic hands-free browser session. The browser scenario includes a simulated interruption, echo, an overlapping affirmative, resumption and an 80-minute simulated clock. The temporary login was disabled and the QA servers were stopped. The updated API, site and worker returned HTTP 200. Physical microphone behavior and live handset audio still require testing.

## 28 December 2026 · Reception and family bookings

- The greeting names MediCare Multispecialty Clinic and asks how to help. The spoken transcript notice was removed. Call history is still saved and the browser keeps its disclosure. Dedicated mobile collection turns and number readbacks are masked in new transcripts. Other utterances can still contain personal information.
- The Deepgram phone agent selects a conversational route and can phrase social replies and questions. The backend uses caller speech, active doctors, actual openings, safety checks and separate confirmation for each write. The local classifier remains a fallback. Browser calls share the booking logic. A rejected multilingual setup can retry with English before transmitting caller audio.
- New registrations collect age in years. Migration 002 stores the reported age and its date without changing known birth dates. Age-only bookings use a random nine-digit reference, registered mobile and full name for later changes. Existing birth-date records keep their prior verification path. Checked counts before and after migration, with 84 patients, 428 appointments and 24 calls unchanged.
- Calls can collect and correct mobile digits across pauses, match unambiguous spoken times and answer questions mid-booking. Multiple visits are caller-initiated. Each has its own patient details, availability check, confirmation and reference. Shared numbers require explicit reuse. The caller can add a visit after booking or stop without undoing earlier visits. Reports distinguish converted calls from appointments.
- Verified with 101 backend and ML tests using medicare_test for integration, 44 isolated voice tests, the React production build, staff workflows in Edge, and a synthetic hands-free browser session. Family examples and speech events were synthetic. The QA servers were stopped and the temporary test login was disabled.
- The local API and website returned ready and the updated worker registered with LiveKit. No inbound telephone test was made. Handset audio quality, provider recognition of real voices and response time still require a live call.

## 27 December 2026 · longer conversations and evaluation

- Replaced the browser turn cap with an inactivity timeout and renewed the public call cookie on accepted turns. PostgreSQL retains complete transcripts while returning only the previous pair for dialogue context. Browser speech now supports interruption, transient microphone retries, a countdown, short playback chunks and a bounded transcript view. Hands-free requests use local wording.
- Added common Urdu and mixed booking expressions, spelled names, name and time corrections, and non-destructive topic changes. Deepgram listens in multilingual mode and speaks English. Overlapped phone session setup and reduced the playout wait after clean responses. Increased protection after measured underruns. A new inbound call is still required to assess handset audio.
- Added staff call summaries, response timing, activity counts, review categories, topic counts and CSV export. The lab includes interactive confusion counts, expanded training distributions, classifier word weights, model comparisons and forecast sensitivity.
- Built 9,800 synthetic training variations. All v2 evaluation partitions are preserved. Expanded TF-IDF and v2 both classified 166 of 196 fresh test requests correctly. Validation macro F1 favored v2. Live intent routing remains v2. Independent de-identified review data can be scored separately.
- Rebuilt the synthetic demand study on 39,787 records. Compared four prior weekdays, fixed holiday dates and additional seasonal terms with the original model. Original calendar XGBoost won on validation and remains the main forecast. The history-based comparison is available separately. No no-show prediction feature was added.
- Verification included 84 passing backend and ML tests with medicare_test, 36 passing isolated phone tests, and synthetic Edge voice assertions including a simulated 80-minute interactive session. Initial Edge shutdown stalled after assertions. See docs/call-quality.md for scope and reproduction.

Initial inspection found an empty workspace. Windows has Python 3.12.10, pip 25.0.1, Node 26.13.0, npm 11.20.0, Git 2.56.0 and PostgreSQL 18.6. PostgreSQL on 5432 accepts connections. Initial non-interactive login required a password. A subsequent authenticated inspection verified medicare_clinic was owned by postgres, with zero user tables. The attached specification ends mid-sentence in section 18.

## 23 December 2026 · implementation checkpoint

- The existing PostgreSQL 18 clinic database was retained. Dedicated schema medicare, login medicare_app, separate medicare_test and medicare_test_app were provisioned. Local dotenv secrets are ignored by Git. The administrator password is not stored by setup. No server authentication settings were changed.
- Revision 001 ran against both targets. Verified 8 specialties, 12 doctors, 18 services, 60 FAQs, 84 synthetic patients and 428 scheduled and historical visits in the initial clinic seed. No fabricated phone activity was seeded.
- FastAPI provides JWT session handling, role checks, Argon2, archive controls, audits, availability, calendar operations, call history, staff messages, FAQ search and reviewed model feedback. PostgreSQL triggers and range exclusions protect doctor and patient slots.
- React/Vite JavaScript dashboard built. Screenshots in docs/screenshots show isolated QA data. Edge verified the desktop, tablet and mobile overview, mobile appointment flow, profiles, browser call, transcript, lab, admin pages and logout. Follow-up browser testing found post-logout refetches and a race when approving predictions. The final Edge run passed after fixing both issues. Production build and dependency checks passed. The temporary test servers were used only on 5180 and 8010.
- Training completed on 700 synthetic phrases. The versioned local joblib artifact is ignored and reproducible from the checked-in dataset and configuration. Held-out accuracy 49.3%, macro F1 46.6%, emergency recall 20%. See docs/MACHINE_LEARNING.md. The classifier is unsuitable for clinical decisions. Independent emergency rules run before administrative steps. The emergency number stays unset because caller location is unknown.
- 43 backend and ML tests passed including the private first-admin setup, account password change and revocation, database exclusions, invalid time, leave and breaks, concurrent requests, rollback, staff permissions, correction gates, emergency interruptions, retrieval and simulated calls. Three offline adapter tests passed including actual Piper synthesis and a simulated inbound agent job, interruptions and hang-up. A Starlette warning flags the future change from httpx to httpx2 in its test client.
- Installed isolated LiveKit Agents 1.9.6, Silero VAD and Piper TTS 1.9.2. Groq model-list API returned 200 and confirmed the two configured IDs. LiveKit authenticated, reported no prior dispatch rules or inbound trunks, and accepted the individual-room MediCare reception rule with agent medicare. Worker registration and local HTTP health verified. CPU-based load fluctuated during builds, so configured one call at a time and preloaded audio models.
- No paid upgrade, rental or external message initiated. No real inbound telephone conversation has been verified. Mubashir confirmed that the existing number shows MediCare reception in the LiveKit dashboard. The SIP list reports zero numbers on its rule object. The caller cannot test now. Run the no-extra-cost acceptance steps in docs/TELEPHONY.md when convenient. Authenticated model listing is separate from live speech transcription. Optional Groq fallback for ambiguous labels stays off by default.

## 23 December 2026 · expanded intent study

- Preserved original dataset, test manifest, model and metrics. The custom labeled synthetic expansion adds 840 training examples, 70 validation records and a separate 196-example test. All 1,806 rows are in ml/evaluation/v2/labeled_dataset.csv. No call transcripts or corrections were used.
- Fitted 16 TF-IDF and logistic regression configurations on 1,255 rows. Selected using only the 215 validation examples. On the same fresh test, accuracy was 61.7% for v1, 84.2% for the larger training set with v1 settings, and 84.7% for v2. On the original test, accuracy improved from 49.3% to 82.1%. Emergency recall was 14/14 fresh and 8/10 original. This is a synthetic text study with no independent author or live audio validation.
- The clinic API reports 2.0-dd80cfae. The ML lab shows both test sets, language results and prediction versions. All 45 backend and ML tests passed. Production frontend build and Edge staff workflows passed. See docs/MACHINE_LEARNING.md to reproduce the experiment. No telephony or provider changes were made for training.

## 23 December 2026 · clinic site and live reporting

- The home page is at http://127.0.0.1:5173/. Staff can use /login, /dashboard and /lab. Replaced the old project wording on sign-in, the dashboard, the voice console, new call greetings and eight default FAQ answers. Updated only unchanged FAQ defaults in the existing clinic database. Historical calls and audit entries were retained.
- Saved the supplied public number +1 (240) 212-3188 in the contact FAQ. The site uses PostgreSQL for the public contact, hours, specialty descriptions, consultation ranges and service fees. Public browser questions are read-only, with optional browser voice input and playback. Medical and appointment changes are outside this public interface. See README.md and docs/ARTWORK.md.
- The ML laboratory now checks the active model against its labeled CSV, reports measured held-out results and provides a searchable dataset with an error filter. Staff usage counts are from PostgreSQL. Existing synthetic v2 model unchanged. Verified automatic loading of a newly installed compatible bundle and rejection of a mismatched CSV. No automatic retraining.
- All 31 tests collected in the current backend and ML suites passed, with the existing Starlette warning. The build, lint checks on edited Python modules and Edge checks passed. Tests exercised fee and hours edits, public number changes, read-only guest questions, dataset filters, appointment creation, predictions, review and sign-out. The installed local API and voice worker returned HTTP 200. No live microphone audio or inbound telephone call was verified. Screenshots are in docs/screenshots.

## 23 December 2026 · ML routing and conversational replies

- The existing v2 classifier routes new requests. Removed the old Groq intent classifier and keyword-first operation routing. An uncertain or contradictory action can trigger clarification. The backend retains call state, identity checks, emergency interruptions and explicit confirmation. It supports fee questions during scheduling, time-of-day preferences and date requests before rescheduling verification.
- Added bounded Groq language generation for greetings, clarification and follow-up questions. Enabled GROQ_REPLIES in the local backend configuration with the existing voice key. Only fixed prompts, selected topics and prior question types go to text generation. Whisper still processes telephone audio. Verified clinic facts and protected booking turns remain local. The public browser assistant remains read-only. No classifier retraining or database migration was needed.
- The staff console and stored transcripts show ML predictions, confidence and reply source. Fixed a stale transcript in Call history discovered by Edge. Updated the setup, ML and telephony guides.
- 49 backend and ML tests passed on the current checkout, including synthetic telephone and browser turns, provider error handling and transaction checks. Three offline voice tests passed. Edge, the production build, Ruff and Prettier passed. Temporary test services stopped and the QA account was disabled. The local API was restarted and the LiveKit worker registered. Groq's model list returned the configured speech and text model IDs. Generation tests used simulated Groq responses. No live completion, quota balance, microphone audio or inbound call was verified.

## 23 December 2026 · inbound phone audio

- The caller reported silence throughout an 88-second incoming call. The clinic recorded 13 caller turns and 14 generated replies. The previous logs could not establish where playback failed. A quiet local test produced a signal even through the old session, so the exact cause remains unconfirmed.
- The worker now sends Piper PCM to a single LiveKit microphone track after it has a subscriber. It protects the start of the greeting, interrupts only on final nonempty caller text, and waits for terminal audio to drain before hangup. Incoming speech recognition and the clinic backend are unchanged.
- Added local playback status and packet counts to the call monitor. The latest snapshot in .local contains no audio, identifiers or transcripts. See docs/TELEPHONY.md for failure checks.
- Six voice tests and Ruff checks passed. Tests used synthetic phrases, simulated SIP subscription and STT, simulated HTTP responses, a real Piper model and a real local LiveKit track. Verified non-silent greeting and reply, interruption, resampling, rejection of silence and subscription failure. Checked both call and room activity before restarting the local worker. The new worker registered, and both local health endpoints returned HTTP 200. Handset playback still needs a new inbound test.

## 23 December 2026 · smoother phone audio

- The caller reported choppy audio after the earlier update. The latest inbound snapshot showed 3 completed replies and 10 interruptions. Short fragments could cut off a whole reply. The old snapshot did not measure network loss or scheduling gaps.
- The phone worker now filters isolated fillers during replies, queues acknowledgements, fades out on real interruptions and buffers 360 ms of audio. Tuned speech detection, reduced full-scale peaks, enabled redundant encoding and disabled discontinuous transmission on the outgoing track. The status monitor now reports backend and Piper timings, the longest feed gap, ignored overlaps and any reported upstream jitter and packet loss.
- 15 offline voice tests passed and Ruff checks passed. A local four-second synthetic tone through the actual LiveKit audio track with three deliberate 240 ms scheduling stalls had 90 ms of gaps before the change and 0 ms afterward in this comparison. This does not measure telephone delivery.
- Checked that no call or active clinic room would be interrupted. Restarted the local worker and verified LiveKit registration. The updated audio still needs a caller listening on a fresh inbound call. No Groq or classifier changes. Ollama reports a local Nemotron 4B model, but memory was limited and no local LLM was loaded or benchmarked.

## 24 December 2026 · appointment matching and hands-free browser calls

- Changed new booking requests to ask for a brief visit reason and timing. An administrative vocabulary matches concerns against the clinic departments. Matching is rule-based, with no classifier retraining or diagnostic claims. A caller may still name a clinician. The system checks the schedules of active clinicians, considers leave and existing visits, and offers up to three times. It checks up to seven days beyond the requested date for alternatives. Booking still requires confirmation and a fresh availability check. Emergency rules run first.
- The public browser panel and staff console now support spoken turns with automatic listening after playback, microphone pause, text fallback and hangup. Guest calls use a separate HTTP-only cookie scoped to each call. The quick information endpoint remains read-only. The backend stores call transcripts and the browser may use a remote speech provider. These workflows are intended for synthetic data, pending clinical and privacy review.
- All 58 backend and ML tests passed on the isolated test setup, with one existing warning. The frontend production build, Edge staff and public workflows, and Edge hands-free test passed. Browser speech events, including duplicate results and a permission failure, were simulated. No physical microphone or new inbound phone conversation was verified. The clinic API was restarted after confirming that calls and rooms were idle.

## 25 December 2026 · Deepgram telephone service and two ML models

- Reproduced intent classifier 2.1-dd80cfae on 1,806 labeled synthetic English, Roman Urdu and mixed-language examples. Six feature variants × four C values were evaluated on validation data. The previous winner remained best. Fresh synthetic test accuracy stayed at 166/196 (84.7%). Closely competing appointment operations now request clarification.
- Added an isolated archive of 39,787 synthetic appointment rows without patient identifiers. The chronological split has 34,232 training, 2,839 validation and 2,716 test rows. XGBoost won the validation comparison. Test MAE was 3.32 bookings per day across 84 days, RMSE 4.42, R² 0.907. Rebuild with `.\.venv\Scripts\python.exe -m ml.training.demand`. No training data was inserted into the clinic calendar.
- Added staff **ML laboratory → Appointment demand** with a seven-day forecast by department, current bookings from PostgreSQL, held-out results and CSV download. The forecast models non-cancelled bookings, including no-shows. It has no clinical validation.
- Integrated Deepgram Voice Agent on the existing LiveKit SIP worker. The local classifier and FastAPI remain responsible for routing, safety checks, confirmation and scheduling. Browser calls retain the independent browser speech path. **Set up Deepgram.cmd** saves a key only in private local configuration. Revoke any key disclosed outside the PC. Monitor free credit and disable automatic paid top-ups in the provider console.
- Verified Deepgram access and exercised an actual synthetic spoken booking request through Deepgram and the isolated medicare_test API. One booking intent produced the clinic's reason question and 4.89 seconds of non-silent response audio. No real patient, phone call or appointment was involved. Verified the existing individual dispatch, checked for idle sessions, restarted the API and confirmed the updated worker registered under `medicare`. No billing changes. Inbound handset audio is pending an actual inbound call.
- Passed 62 backend and ML tests on medicare_test and 20 isolated voice tests. Edge staff, demand, mobile and hands-free browser checks passed. Disabled the temporary account and stopped both QA servers. Restart instructions and provider checks are in docs/TELEPHONY.md.

## 25 December 2026 · conversational interruptions on phone and browser

- Reviewed recent routing without printing caller data. Greetings, connection checks and wellbeing questions now match complete utterances before structured answers. Repeat and pause requests preserve the current step. A connection check can be followed by another check. A yes or no to the sound check cannot confirm or cancel an appointment.
- The local model still routes requests and the clinic checks the actual transcript, safety and authorization. For conversational goals, Deepgram writes a short reply using the call context and the next question. The worker screens that wording and reports it with the next turn or hangup. Staff history labels Deepgram wording. Protected facts, emergency guidance, identity checks and action results use the clinic's exact response. Verified wording goes directly to Deepgram speech after the tool response.
- Live Deepgram checks used fictional input with an isolated medicare_test API. A long sequence timed out. Shorter checks returned generated audio for a wellbeing question, a connection check and a repeated greeting during scheduling. A separate check verified the complete slot response via direct speech without a corrective second response. No live booking was made. Service checks do not establish end-to-end handset performance.
- 74 backend and ML tests plus 29 voice tests passed. Frontend production build, Ruff and local endpoint checks passed. The isolated voice API was stopped. Rechecked the clinic for active callers, restarted the clinic API and registered the updated LiveKit worker. No new public telephone call was placed as part of verification.

## 25 December 2026 · telephone playback latency

- The recent Deepgram call showed a 2,719 ms maximum gap feeding LiveKit, three interrupted replies, 3 ms reported jitter and zero reported packet loss on the monitored connection. These do not identify which upstream component delayed playback.
- The phone worker now uses 8 kHz G.711 μ-law between the laptop and Deepgram, retaining Aura-2 Thalia. It decodes into the existing 16 kHz LiveKit track. Audio payload per direction falls from 256 to 64 kb/s. A short initial reserve grows on later turns after an estimated stall. The startup wait is capped by a timer and interruption discards pending audio. Keep Python 3.12 for the audioop module. The test suite reports its deprecation warning.
- Standalone greetings and audio checks can skip a second model exchange. The backend still evaluates every observed caller turn. Voice screening, protected wording and transaction checks remain active. The local status command adds transcript-to-audio delay, buffer wait, provider gap and estimated playback stall.
- All 34 voice tests passed. Live Deepgram smoke checks used synthetic speech, local LiveKit audio frames and a simulated clinic handler. Timing varied. On the final check the reply arrived 604 ms after its transcript, buffered for 118 ms and the estimated maximum playback stall was 129 ms. Both replies completed. This does not measure carrier or handset latency. The idle worker was restarted and registered with LiveKit. A new inbound handset check remains outstanding.

## 25 December 2026 · clinic questions during scheduling

- The latest telephone transcript showed eight copies of one date prompt. No local call audio or recent LiveKit clinic egress recording was found. Routing was checked using the stored transcript without copying call text, replaying it against the database or placing a call.
- Clinic overview, location, parking, hours and walk-in questions now take precedence over structured booking answers on telephone and browser calls. Read-only responses use PostgreSQL clinic facts. A second overview request provides examples of services. General questions and hesitations leave the existing visit state intact. An uncertain caller can ask for the earliest slots without committing anything.
- Added synthetic regression tests for interruptions, short follow-ups, updated addresses, walk-ins, uncertain dates, emergency priority and returning to the selected department. All 80 backend and ML tests passed on medicare_test. Ruff and whitespace checks passed. The API restarted after idle checks. Both API paths and worker returned HTTP 200. Post-change inbound playback remains unverified.

## 28 December 2026 · natural conversation, phone-number capture and lab cleanup

- Added an optional LLM second opinion for intent (`GROQ_INTENT_FALLBACK`, off by default, existing Groq key/model). It runs only when the local classifier is low-confidence, near-tied between operations, or contradicted by action words or negation. Only that one utterance is sent, never when it contains digits or personal details; the reply must be one of the 14 classifier labels and the existing rule vetoes still apply. Provider errors, timeouts and rate limits fall back to the previous clarification reply. FastAPI remains the only path to booking, cancellation and rescheduling. Test mode forces the fallback off.
- Phone-number capture: partial numbers now accumulate across turns instead of failing, Roman Urdu digit words and "double/triple" are understood, the number is read back in 03xx xxx xxxx chunks, "nahi, akhri digit 5 hai" style corrections fix one digit, and a wrong number re-asks without discarding the booking. The confirmation recap shows the mobile's last four digits, and a failed identity check allows one retry before asking for staff. Two consecutive unclear turns now offer concrete choices and a staff message instead of repeating the same clarifying question. Completion messages state the next step.
- Deepgram path: the 75-second silence budget now restarts when the agent finishes speaking, and the agent prompt notes Roman Urdu mixing. No LiveKit number, dispatch or provider configuration changed. Real inbound handset audio remains unverified.
- ML laboratory cleanup: both tabs kept. Removed the intent tab's model-detail duplicates, "more data" comparison panel and confusion-matrix panel, and the demand tab's actual-vs-predicted chart, model-comparison table and booking-history split panel. Key metrics, utterance test, prediction review, dataset browsing, seven-day forecast, department mix and CSV download remain. Datasets, reports and backend data unchanged.
- Verification here: 20 new mocked unit tests passed (fallback success/invalid label/provider failure/rate-limit/personal-data skip/high-confidence no-call, phone capture). Edited JSX files passed a syntax transform check. The full backend/ML suite needs the isolated medicare_test PostgreSQL on the clinic laptop and was not run in this environment.

## 28 December 2026 · intent model v4, conversation quality, fees, lookup

- Intent classifier v4: synthetic corpus expanded to 6,522 labeled examples
  (5,000 train / 906 validation / 476 held-out test / 140 historical), same
  TF-IDF + logistic regression architecture. Held-out synthetic accuracy
  430/476 (90.3%), macro F1 90.5%. Reproduce locally with
  `python -m ml.training.train_v4`; the model bundle stays gitignored and the
  ML laboratory measures the loaded model live. Same-author synthetic data;
  emergency rules still run first.
- Conversation quality: mid-booking interruptions (fees, timings, parking,
  location, walk-ins, Roman Urdu) now answer and resume the exact pending
  step with collected details preserved, including two interruptions in a
  row. Stating a concern after a general doctor was assumed switches
  department. Roman Urdu family counts (do/teen bachon) start group booking.
- Consultation fee (from the doctor record) now appears in the booking recap
  before confirmation and in the completion message with the reference.
- Landing page: "Check your appointment" lookup by booking reference plus
  booking mobile number; essentials only, rate limited, mismatch message
  never reveals which part was wrong.
- Verification here: 55 stubbed/unit tests passed (conversation quality,
  interruptions at every booking step, lookup, phone capture, intent
  fallback, ML corpus). Full suite still needs medicare_test PostgreSQL on
  the clinic laptop; real handset call remains unverified.

## Resume

Read README.md. Start the clinic API on 8000, Vite on 5173 and the SIP worker separately. Check running processes first to avoid duplicate workers. If no administrator exists, double-click Create clinic admin.cmd for the local prompt. For phone status, run .\.venv\Scripts\python.exe -m scripts.call_status. Keep the test reset isolated. Do not display keys or raw call logs. The original specification stops mid-sentence in section 18. Optional fine-tuning, local LLMs, embeddings and GPU notebooks are outside the current implementation.
