# MediCare Multispecialty Clinic

MediCare combines a clinic home page, staff workspace, PostgreSQL scheduling, intent classification, appointment forecasting and a LiveKit phone receptionist powered by Deepgram Voice Agent. The local installation uses synthetic records. It provides administrative information only. Keep real patient information out of this installation.

![MediCare home page](docs/screenshots/landing.png)

![Clinic overview with fictional records](docs/screenshots/dashboard.png)

## Run the project (copy-paste)

Open the project folder in VS Code. Do these steps **in order**. Paste each
command in a terminal and press Enter. Stop any running terminal with Ctrl+C.

**Step 1 - get the latest code (one terminal, project main folder):**

```powershell
git pull
```

**Step 2 - database update (same terminal):**

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

**Step 3 - train the intent model (same terminal):**

```powershell
.\.venv\Scripts\python.exe -m ml.training.train_v4
```

**Step 4 - start three separate terminals**
(Terminal menu -> New Terminal, three times). Paste one block in each
terminal and press Enter. Keep all three terminals open while using the
project.

**Terminal 1 - backend (start this first):**

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 - frontend (website):**

```powershell
cd frontend
npm.cmd run dev
```

Then open http://127.0.0.1:5173/ in the browser
(staff sign-in: http://127.0.0.1:5173/login).
API health check: http://127.0.0.1:8000/api/health should report ready.

**Terminal 3 - voice worker (only for phone calls):**

```powershell
.\.venv-voice\Scripts\python.exe -m voice_agent.worker start
```

Wait until the worker shows it is registered, then call the clinic number.
Do not start a second worker while one is already running.

Notes:

- PostgreSQL must be running, and the laptop must stay awake with internet
  access for phone calls.
- First time only: create the clinic admin by double-clicking
  **Create clinic admin.cmd** (or run
  `.\.venv\Scripts\python.exe -m backend.scripts.admin`).
- The LLM intent fallback is on by default when a Groq key is configured;
  it only helps when the local intent model is unsure, and never receives
  phone numbers or other digits. Disable with `GROQ_INTENT_FALLBACK=false`
  in `backend/.env`.
- Telephone setup details: [voice guide](docs/TELEPHONY.md). Check
  [costs and limits](docs/PROVIDER_COSTS.md) before connecting a number.

## Clinic home page

The home page uses the clinic database for the public phone, hours, service fees and specialty descriptions. Consultation fee ranges reflect active doctors. Administrators can update these entries under **Knowledge base**. Edit **What is your contact number?** with a number starting with + and the country code. Keep the contact number and opening hours question titles in place. Staff edits appear on reload or on the next 30-second refresh in an active tab. Updating the displayed number does not change LiveKit routing.

Open **Talk in browser** on the clinic home page. Use **Start call** for hands-free appointments or the quick question box for read-only information. For calls, allow the microphone, listen for the greeting and speak when you see **Listening**. The microphone pauses during replies and resumes automatically. You can pause, type, resume or end a call. If speech is unavailable, typed turns still work. This route does not need a telephone number or a LiveKit connection. Speech recognition depends on the browser and may use its provider's servers.

See the [mobile home page](docs/screenshots/landing-mobile.png), [browser conversation](docs/screenshots/reception-mobile.png) and [illustration details](docs/ARTWORK.md).

## Conversation flow

The staff voice console, public browser calls and the LiveKit worker share the same appointment logic. The local classifier routes requests. For a new booking, the receptionist asks for a brief reason and availability. A local vocabulary maps common concerns to clinic departments. It does not infer a disease or give medical advice. When the reason is unclear the caller can choose a general consultation or ask for staff. The receptionist checks active clinicians, their working hours, leave, breaks and existing visits. It offers up to three times with the earliest matching clinician. The clinic rechecks the slot at confirmation. Emergency rules interrupt scheduling before routine routing.

A visitor's browser receives an HTTP-only cookie scoped to the individual call. It cannot open staff history. Use fictional details when testing. Call transcripts are stored in PostgreSQL and authorized staff can review them.

For telephone calls, LiveKit carries the audio. Deepgram Voice Agent transcribes speech and uses the conversational context to answer greetings, connection checks and routine questions. The local intent model and FastAPI control appointment actions. For verified facts, safety guidance and appointment changes, the worker checks the spoken wording against the clinic response. Saying “Can you hear me?” or “Please repeat that” preserves the pending task. Deepgram processes caller audio and clinic replies, so use fictional information only. Keep the existing `medicare` dispatch and use **Set up Deepgram.cmd** to save or replace a private key on this PC. Check [free allowances](docs/PROVIDER_COSTS.md) before a call.

Browser calls keep their own speech recognition and playback. Optional Groq wording for browser calls and the older phone mode is controlled by `GROQ_REPLIES`. Deepgram calls skip this wording step. Separately, the Groq intent fallback (on by default when a key exists; `GROQ_INTENT_FALLBACK=false` disables it) lets Groq label one unclear request when the local classifier is low-confidence or near-tied, instead of asking the caller to repeat themselves. Only that single utterance is sent, and only when it contains no digits or personal details; the reply must be one of the classifier's 15 labels (including check_appointment for an existing visit) plus optional non-sensitive specialty, period and day hints, rule vetoes still apply, and FastAPI alone authorizes booking changes. Checking, rescheduling or cancelling an existing appointment never asks the caller to dictate a mobile number: reference plus patient name verifies it, and a forgotten reference is found by patient name and age. On phone bookings the caller-ID number is offered with a short last-four confirmation, with manual entry if declined. Mobile numbers are captured digit by digit in English or Roman Urdu, may arrive across several turns, and a dropped opening 03 is completed automatically and read back in the booking recap for confirmation. The **Voice console** and **Call history** show predictions for new requests. The workflow handles structured replies such as phone digits. See [telephone configuration](docs/TELEPHONY.md).

## Staff workflows

- Open **Appointments**. Switch between list and calendar. Select an active clinician and patient. A submitted visit becomes visible after database commit. A failed time change leaves the old visit intact.
- Open **Voice console** and select **Start call**. Say “I want to book an appointment”, then “A toothache, Monday morning”. Ask about the fee or choose “first”. Give fictional contact and birth details. Listen to the summary before confirming. Say “start over” to abandon the request.
- In a fresh call ask “How much does Dr Raza charge?” and “Is parking available?” or request a human. Staff can review messages. No automatic transfer is claimed. Try an emergency phrase in the voice console while a booking is pending. It should end with immediate emergency guidance and no new appointment.
- Check **Call history**, **Overview** and **Activity log**. Browser calls and telephone calls have distinct sources. The charts use the selected period in Asia/Karachi. Patient and active doctor counts are current totals. All records are fictional. The screenshots use the isolated QA database, including simulated calls.
- Use **ML laboratory** to test an utterance, check the key metrics, submit a correction, or view the seven-day demand forecast. Read [the classifier study guide](docs/MACHINE_LEARNING.md) before presenting results. Model v2 trained on 1,255 of [1,806 labeled text requests](ml/evaluation/v2/labeled_dataset.csv). It scored 84.7% on 196 new synthetic test requests and 82.1% on the 140 original test requests. It missed two original emergencies. The receptionist also uses independent safety rules and database tools.
- Open **ML laboratory → Appointment demand** to compare the next seven days of expected bookings with the current calendar. Select a day to see its department breakdown. XGBoost learned from a separate [synthetic history](ml/datasets/synthetic_appointments.csv) with 39,787 rows across all splits. The average absolute error was 3.32 bookings per day over 84 held-out synthetic days. Calendar changes update the comparison and schedule changes affect capacity. The model is not retrained on staff or patient records.

## Access and storage

| Role | Permissions |
| --- | --- |
| Administrator | Staff, audit, clinic knowledge, doctor schedules, patient and appointment management, transcripts and ML reviews |
| Receptionist | Manage patients and visits, inspect doctors and knowledge, operate calls and propose corrections |
| Doctor | View linked visits, linked patient demographics and the clinician directory, record attendance on own visits |

Argon2 hashes passwords. A one-hour JWT is sent in an HttpOnly, SameSite Strict cookie. There is no long-lived refresh token. Password changes, logout and deactivation revoke outstanding sessions via an account version. Loopback HTTP uses COOKIE_SECURE=false. HTTPS and strengthened identity, privacy, logging, rate limiting and recovery controls are necessary before any real deployment.

SQLAlchemy sessions run parameterised PostgreSQL statements. Bookings lock the doctor and patient, calculate local slots, and rely on trigger validation plus GiST exclusion constraints for both schedules. Time intervals are half-open. A unique request ID prevents duplicate submission. Appointments use timestamptz. Inactive records preserve history. The application uses logical archival instead of hard deletes. The app roles own only their respective clinic schemas and cannot create databases or roles. For deployment separate schema migration ownership from runtime grants.

The application stores transcripts, messages, history, dates of birth and fictional phone numbers in local PostgreSQL. Use synthetic content. Do not expose Vite or the API to a LAN or the internet. Never upload .env files, .local, model binaries or logs. Load only Joblib artifacts you trained yourself.

## Reproduce on a fresh installation

Use Python 3.12, PostgreSQL 18 on 127.0.0.1:5432, Node and npm. No Docker or administrator shell is needed. The existing empty database must be named medicare_clinic. The one-time configuration tool reads the postgres password with getpass. It uses driver parameters so punctuation in the password is safe. It inspects the target before writing, provisions a role and schema and creates a separate medicare_test database if absent. Do not use it to adopt an unrelated database. It will exit on existing roles, tables or an existing test database. Existing local .env files are preserved.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
.\.venv\Scripts\python.exe scripts/configure.py
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.scripts.seed
.\.venv\Scripts\python.exe -m ml.training.train
.\.venv\Scripts\python.exe -m ml.training.expand
.\.venv\Scripts\python.exe -m ml.training.train_v4
.\.venv\Scripts\python.exe -m ml.training.demand
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

For a manual database URL use a dedicated account with search_path=medicare. Percent-encode the username and password components using urllib.parse.quote(value, safe=""). Do not include a raw password on a shell command line. The example files contain no credentials.

## Testing

Run from the root. Only the isolated **medicare_test** database may be cleared. Its tables are reset for test fixtures. Use a separate PowerShell window for tests.

```powershell
$env:CLINIC_TEST='1'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q backend/tests ml/tests
Remove-Item Env:CLINIC_TEST
.\.venv-voice\Scripts\python.exe -m pytest -q voice_agent/tests
```

For browser tests, after pytest start `.\.venv\Scripts\python.exe -m scripts.browser_server` in one terminal. In a second terminal run the commands below. Use a third terminal for `npm.cmd --prefix frontend test`. It opens headless Edge on localhost, using a generated account in the isolated database. Screenshots are written to docs/screenshots. Stop the QA servers afterward.

```powershell
$env:CLINIC_API='http://127.0.0.1:8010'
npm.cmd --prefix frontend run dev -- --port 5180
```

See [progress and limitations](PROGRESS.md) for verification status and [the plan](PROJECT_PLAN.md) for scope.
