import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  AudioLines,
  Baby,
  Bone,
  ChevronDown,
  Clock3,
  Eye,
  HeartPulse,
  Menu,
  Mic,
  Phone,
  ScanFace,
  Search,
  Send,
  Smile,
  Stethoscope,
  UserRound,
  Venus,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { api, money, useData } from "./ui";
import "./landing.css";
import BrowserCall from "./BrowserCall";

const icons = {
  "General Medicine": Stethoscope,
  Cardiology: HeartPulse,
  Dermatology: ScanFace,
  Paediatrics: Baby,
  Orthopaedics: Bone,
  Gynaecology: Venus,
  Dentistry: Smile,
  Ophthalmology: Eye,
};

function Popup({ title, close, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="lp-dialog"
      aria-labelledby="popup-title"
      onCancel={close}
    >
      <div className="lp-dialogTop">
        <h2 id="popup-title">{title}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function PhoneLink({ phone, className = "" }) {
  if (!phone) return null;
  return (
    <a className={className} href={"tel:" + phone.replace(/[^+0-9]/g, "")}>
      <Phone aria-hidden />
      {phone}
    </a>
  );
}

function Prices({ services }) {
  const [filter, set] = useState("");
  const matches = services.filter((s) =>
    (s.name + " " + s.description)
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  );
  return (
    <>
      <div className="lp-filter">
        <Search />
        <input
          aria-label="Search services"
          placeholder="Search services"
          type="search"
          value={filter}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <div className="lp-prices" tabIndex={0}>
        {matches.map((s) => (
          <div key={s.name}>
            <div>
              <strong>{s.name}</strong>
              <small>{s.description}</small>
            </div>
            <b>{money(s.fee)}</b>
          </div>
        ))}
        {!matches.length && <p>No matching services. Try another search.</p>}
      </div>
    </>
  );
}

function GuestTranscript({ messages }) {
  return (
    <div className="messages" role="log" aria-label="Call transcript">
      {messages.map((m, i) => (
        <article key={i} className={m.role === "Caller" ? "mine" : ""}>
          <small>{m.role === "Caller" ? "You" : "Receptionist"}</small>
          {m.text}
        </article>
      ))}
    </div>
  );
}

function Reception({ phone }) {
  return (
    <BrowserCall guest Transcript={GuestTranscript}>
      <Questions phone={phone} />
    </BrowserCall>
  );
}

function Questions({ phone }) {
  const Recognition =
    window.SpeechRecognition || window.webkitSpeechRecognition;
  const speech = window.speechSynthesis;
  const [draft, setDraft] = useState("");
  const [turns, update] = useState([]);
  const [audio, setAudio] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const mic = useRef(null),
    log = useRef(null),
    pending = useRef(null);
  useEffect(
    () => () => {
      mic.current?.abort();
      pending.current?.abort();
      speech?.cancel();
    },
    [speech],
  );
  useEffect(() => {
    log.current.scrollTop = log.current.scrollHeight;
  }, [turns, busy]);
  function dictate() {
    if (mic.current) {
      mic.current.stop();
      return;
    }
    speech?.cancel();
    setError("");
    const recognizer = new Recognition();
    recognizer.lang = "en-US";
    mic.current = recognizer;
    recognizer.onresult = (e) =>
      setDraft(e.results[0][0].transcript.slice(0, 600));
    recognizer.onend = () => {
      mic.current = null;
      setListening(false);
    };
    recognizer.onerror = () =>
      setError(
        "I couldn't hear you. Check microphone access or type your question.",
      );
    try {
      recognizer.start();
      setListening(true);
      if (speech) setAudio(true);
    } catch {
      recognizer.onend();
      recognizer.onerror();
    }
  }
  async function ask(question) {
    const text = question.trim();
    if (busy || listening || !text) return;
    const req = new AbortController();
    pending.current = req;
    setBusy(true);
    setError("");
    speech?.cancel();
    try {
      const { reply } = await api("clinic/ask", "POST", { text }, req.signal);
      if (req.signal.aborted) return;
      update((old) => [...old, { text, reply }]);
      setDraft("");
      if (audio && speech) speech.speak(new SpeechSynthesisUtterance(reply));
    } catch (e) {
      if (!req.signal.aborted) setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="lp-assistant">
      <div className="lp-chat" role="log" aria-label="Conversation" ref={log}>
        <p>
          Hello! I’m MediCare’s AI receptionist. Ask me about clinic hours,
          services or fees. Please leave out personal and medical details.
        </p>
        {turns.map(({ text, reply }, n) => (
          <div key={n}>
            <p className="lp-request">{text}</p>
            <p>{reply}</p>
          </div>
        ))}
        {busy && <p>Checking…</p>}
      </div>
      {!turns.length && (
        <div className="lp-choices">
          {["When do you open?", "How much is an ECG?"].map((q) => (
            <button key={q} disabled={busy || listening} onClick={() => ask(q)}>
              {q}
            </button>
          ))}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(draft);
        }}
      >
        <input
          maxLength={600}
          aria-label="Clinic question"
          placeholder={listening ? "Listening…" : "Ask a question…"}
          value={draft}
          disabled={busy || listening}
          onChange={(e) => setDraft(e.target.value)}
        />
        {Recognition && (
          <button
            type="button"
            disabled={busy}
            aria-label={listening ? "Stop listening" : "Dictate question"}
            aria-pressed={listening}
            onClick={dictate}
          >
            <Mic />
          </button>
        )}
        <button
          aria-label="Send question"
          disabled={busy || listening || !draft.trim()}
        >
          <Send />
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      <div className="lp-sound">
        {speech && (
          <button
            aria-pressed={audio}
            disabled={busy}
            onClick={() => {
              speech.cancel();
              setAudio(!audio);
            }}
          >
            {audio ? <Volume2 /> : <VolumeX />}Voice replies{" "}
            {audio ? "on" : "off"}
          </button>
        )}
        <PhoneLink phone={phone} />
      </div>
      <small>
        {Recognition
          ? "Your browser may send audio to its speech provider. Review your words before sending."
          : "Microphone input is unavailable in this browser. Type your question above."}{" "}
        For emergencies, contact local emergency services immediately.
      </small>
    </div>
  );
}


function AppointmentLookup() {
  const [reference, setReference] = useState("");
  const [mobile, setMobile] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const data = await api("clinic/lookup", "POST", { reference, mobile });
      if (data.found) setResult(data.appointment);
      else setError(data.message);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const when = result
    ? new Intl.DateTimeFormat("en-GB", {
        timeZone: "Asia/Karachi",
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
      }).format(new Date(result.starts))
    : "";
  return (
    <section className="lp-wrap lp-lookup" id="my-appointment">
      <div>
        <div className="lp-kicker">Already booked?</div>
        <h2>Check your appointment</h2>
        <p>
          Enter the booking reference you received at the end of your call,
          together with the mobile number used for the booking.
        </p>
      </div>
      <form className="lp-lookupForm" onSubmit={submit}>
        <label>
          Booking reference
          <input
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            inputMode="numeric"
            autoComplete="off"
            placeholder="e.g. 123456789"
            required
          />
        </label>
        <label>
          Mobile number
          <input
            value={mobile}
            onChange={(e) => setMobile(e.target.value)}
            inputMode="tel"
            autoComplete="tel"
            placeholder="e.g. 0345 1234567"
            required
          />
        </label>
        <button className="lp-btn lp-call" disabled={busy}>
          {busy ? "Checking…" : "Check appointment"}
        </button>
        {error && <p role="alert">{error}</p>}
        {result && (
          <div className="lp-lookupResult" role="status">
            <h3>
              {result.patient} · {result.status}
            </h3>
            <p>
              Dr {result.doctor} ({result.specialty})
              <br />
              {when} (Pakistan time)
              <br />
              Consultation fee: {money(result.fee)}, payable at the clinic
              <br />
              Reference: {result.reference}
            </p>
          </div>
        )}
      </form>
    </section>
  );
}

export default function Landing({ brand }) {
  const { data, isError, refetch } = useData("clinic");
  const { phone, specialties = [], services = [], hours } = data || {};
  const [popup, show] = useState(null);
  const [open, toggle] = useState(false);
  const [expanded, expand] = useState(false);
  const talk = () => show("reception");
  const prices = () => show("prices");
  const browser = (
    <button className="lp-btn lp-browser" onClick={talk}>
      <AudioLines />
      Talk in browser
    </button>
  );
  return (
    <div className="landing" id="home">
      <div className="lp-wrap lp-top">
        <a href="#home">{brand}</a>
        <div
          role="navigation"
          aria-label="Main"
          id="lp-links"
          className={open ? "lp-links visible" : "lp-links"}
          onClick={() => toggle(false)}
        >
          <a href="#home">Home</a>
          <a href="#services">Services</a>
          <a href="#reception">AI receptionist</a>
          <a href="#my-appointment">My appointment</a>
          <a href="#contact">Contact</a>
        </div>
        <PhoneLink className="lp-topPhone" phone={phone} />
        <a className="lp-staff" href="/login">
          <UserRound />
          Staff sign in
        </a>
        <button
          className="lp-menu"
          aria-label="Navigation menu"
          aria-controls="lp-links"
          aria-expanded={open}
          onClick={() => toggle(!open)}
        >
          {open ? <X /> : <Menu />}
        </button>
      </div>
      <div role="main">
        <div className="lp-hero">
          <div className="lp-photo">
            <img
              src="/consultation.png"
              alt="A doctor listening to a patient during a consultation"
              fetchPriority="high"
            />
          </div>
          <div className="lp-wrap lp-headline">
            <div className="lp-kicker">MediCare Multispecialty Clinic</div>
            <h1>
              Your health,
              <br />
              <em>one call away.</em>
            </h1>
            <p>
              Find a specialist, check fees or book a visit. Call our AI
              receptionist or ask a question in your browser.
            </p>
            <div className="lp-actions">
              <PhoneLink phone={phone} className="lp-btn lp-call" />
              {browser}
              {!phone && (
                <a className="lp-btn" href="#services">
                  Our services <ArrowRight />
                </a>
              )}
            </div>
            {hours && (
              <div className="lp-hours">
                <Clock3 />
                {hours}
              </div>
            )}
          </div>
          <div className="lp-floatWrap lp-wrap">
            <button className="lp-float" onClick={talk}>
              <span className="lp-wave">
                <AudioLines />
              </span>
              <span>
                AI receptionist<small>Speak in your browser</small>
              </span>
              <ArrowUpRight />
            </button>
          </div>
        </div>
        <section className="lp-wrap lp-services" id="services">
          <div className="lp-sectionHead">
            <div>
              <div className="lp-kicker">Our services</div>
              <h2>Specialist care</h2>
            </div>
            {!!services.length && (
              <button className="lp-text" onClick={prices}>
                View all services &amp; fees <ArrowRight />
              </button>
            )}
          </div>
          {isError ? (
            <div role="alert">
              We couldn’t load the clinic directory.{" "}
              <button className="lp-text" onClick={() => refetch()}>
                Try again
              </button>
            </div>
          ) : !data ? (
            <p role="status">Loading clinic services…</p>
          ) : (
            <div className="lp-cards">
              {specialties.slice(0, expanded ? undefined : 4).map((s) => {
                const Icon = icons[s.name] || Stethoscope;
                return (
                  <button key={s.name} onClick={() => show(s)}>
                    <span className="lp-icon">
                      <Icon />
                    </span>
                    <ArrowUpRight />
                    <h3>{s.name}</h3>
                    <p>{s.description}</p>
                  </button>
                );
              })}
            </div>
          )}
          {specialties.length > 4 && (
            <button
              className="lp-more"
              aria-expanded={expanded}
              onClick={() => expand(!expanded)}
            >
              {expanded ? "Show fewer specialties" : "All specialties"}
              <ChevronDown />
            </button>
          )}
        </section>
        <section className="lp-reception" id="reception">
          <div className="lp-wrap">
            <div>
              <div className="lp-kicker">AI receptionist</div>
              <h2>How can we help?</h2>
              <p>
                Call by phone or start a browser call to book or change a visit.
                Give a brief reason and a time that works for you. The
                receptionist checks the schedule.
              </p>
              <p>
                For quick questions about services, hours or fees, you can also
                type or dictate a message without starting a call.
              </p>
            </div>
            <div className="lp-contact" id="contact">
              <h3>Contact MediCare</h3>
              <PhoneLink className="lp-number" phone={phone} />
              {hours && <p>{hours}</p>}
              {browser}
            </div>
          </div>
        </section>
        <AppointmentLookup />
      </div>
      <footer className="lp-wrap lp-footer">
        {brand}
        <small>
          For emergencies, contact local emergency services immediately.
        </small>
        <PhoneLink phone={phone} />
        <a href="/login">
          Staff sign in <ArrowUpRight />
        </a>
      </footer>
      {popup && (
        <Popup
          title={
            popup === "prices"
              ? "Services & fees"
              : popup === "reception"
                ? "AI receptionist"
                : popup.name
          }
          close={() => show(null)}
        >
          {popup === "prices" ? (
            <Prices services={services} />
          ) : popup === "reception" ? (
            <Reception phone={phone} />
          ) : (
            <div className="lp-specialty">
              <p>{popup.description}</p>
              {popup.low != null && (
                <h3>
                  Consultation fee · {money(popup.low)}
                  {popup.high !== popup.low && " – " + money(popup.high)}
                </h3>
              )}
              <div className="lp-actions">
                <PhoneLink phone={phone} className="lp-btn lp-call" />
                {browser}
              </div>
            </div>
          )}
        </Popup>
      )}
    </div>
  );
}
