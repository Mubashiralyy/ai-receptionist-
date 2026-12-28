import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AudioLines,
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  Send,
  Volume2,
  VolumeX,
} from "lucide-react";
import { api } from "./ui";
import "./browserCall.css";

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const synth = window.speechSynthesis;
const labels = {
  connecting: "Connecting…",
  speaking: "Receptionist speaking",
  listening: "Listening…",
  thinking: "Checking…",
  recovering: "Reconnecting microphone…",
  paused: "Microphone paused",
  ended: "Call ended",
  ending: "Ending call…",
};

// Headphone mode only accepts a new conversational interruption over playback.
// A spoken confirmation, name, time or number must arrive in a normal listening turn.
function cutsIn(transcript, reply) {
  const tokens = (text) => text.toLowerCase().match(/[\p{L}\p{M}']+/gu) || [];
  const words = tokens(transcript);
  const phrase = words.join(" ");
  if (
    !phrase ||
    /\d/.test(transcript) ||
    /^(?:yes|confirm|i confirm|جی ہاں|ہاں)\b/.test(phrase)
  )
    return false;
  const playing = new Set(tokens(reply));
  if (words.every((word) => playing.has(word))) return false;
  return (
    /^(?:(?:oh|sorry|please|actually|hey|okay|ok|but|and) )*(?:wait|stop|hold on|excuse me|hang on|just a second|i have a question|i want to ask|i don't want|can i|can you|could you|do you|are you|what|what's|how|who|why|when|where|which|tell me|let's|i need to speak|please transfer|i want to speak|my question)(?: |$)/.test(
      phrase,
    ) || /^(?:رکیں|سنو|کیا|کہاں|کب|کیسے)/u.test(phrase)
  );
}

// Prefer sentence breaks so a final word or part of a number isn't spoken alone.
function speechChunks(reply) {
  const chunks = [];
  for (const sentence of reply.split(/(?<=[.!?۔؟])\s+/u)) {
    for (const part of sentence.match(/.{1,190}(?:\s+|$)|\S+/gu) || []) {
      const line = part.trim();
      const previous = chunks.at(-1);
      if (previous && previous.length + line.length < 190)
        chunks[chunks.length - 1] += " " + line;
      else if (line) chunks.push(line);
    }
  }
  return chunks.length ? chunks : [reply];
}

// Detached callbacks are ignored after a pause, hangup or new call.
export default function BrowserCall({
  guest = false,
  Transcript,
  children,
  onStart,
}) {
  const base = guest ? "calls/browser" : "calls";
  const query = useQueryClient();
  const current = useRef(null),
    log = useRef(null);
  const [phase, setPhase] = useState("idle"),
    [messages, setMessages] = useState([]);
  const [draft, write] = useState(""),
    [error, warn] = useState("");
  const [enabled, setEnabled] = useState(false),
    [sound, setSound] = useState(Boolean(synth));
  const [language, chooseLanguage] = useState("en-PK");
  const [interruptions, setInterruptions] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [remaining, setRemaining] = useState(null);
  const active = phase !== "idle" && phase !== "ended";
  const busy = ["connecting", "thinking", "ending"].includes(phase);

  function stopInterruption(s) {
    const mic = s.overlap;
    s.overlap = null;
    clearTimeout(s.overlapTimer);
    mic?.abort();
  }

  function stopMedia(s) {
    stopInterruption(s);
    clearTimeout(s.timer);
    const mic = s.mic;
    s.mic = null;
    mic?.abort();
    if (s.speech) {
      s.speech = null;
      synth?.cancel();
    }
  }
  function disconnect(s) {
    if (!s || s.closed) return;
    s.closed = true;
    stopMedia(s);
    if (s.data && !s.data.done && !s.pending) {
      api(
        base + "/" + s.data.id,
        "POST",
        { turn: s.data.turn, text: "end call" },
        undefined,
        true,
      ).catch(() => {});
    }
  }
  useEffect(() => {
    const leave = () => {
      disconnect(current.current);
      current.current = null;
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, []);
  useEffect(() => {
    const box = log.current?.querySelector(".messages");
    if (box) box.scrollTop = box.scrollHeight;
  }, [messages]);

  useEffect(() => {
    if (!active) return;
    function check() {
      const s = current.current;
      if (!s || s.closed || s.ending || s.data?.done) return;
      const now = Date.now();
      setElapsed(Math.floor((now - s.started) / 1000));
      const left = Math.ceil((s.lastInput + 29 * 60000 - now) / 1000);
      setRemaining(left <= 60 ? Math.max(0, left) : null);
      if (left <= 0 && !s.pending) end(s);
      else if (s.mic && !document.hidden && now - s.lastMicEvent > 90000) {
        // Some devices silently lose recognition after a suspended tab.
        stopMedia(s);
        listen(s);
      }
    }
    const timer = setInterval(check, 1000);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [active]);

  function pause(s, message = "") {
    stopMedia(s);
    s.voice = false;
    setEnabled(false);
    setPhase("paused");
    warn(message);
  }

  function listen(s) {
    if (s.closed || s.ending || s.data?.done || s.pending || s.speech || s.mic)
      return;
    if (!s.voice || !Recognition) {
      setPhase("paused");
      return;
    }
    clearTimeout(s.timer);
    try {
      const mic = (s.mic = new Recognition());
      s.lastMicEvent = Date.now();
      mic.lang = s.language === "ur-PK" ? "ur-PK" : "en-PK";
      mic.continuous = false;
      mic.interimResults = false;
      mic.onstart = () => {
        if (s.mic === mic) setPhase("listening");
      };
      mic.onspeechstart = () => {
        if (s.mic === mic) s.lastMicEvent = Date.now();
      };
      mic.onresult = (e) => {
        if (s.mic !== mic) return;
        const text = Array.from(e.results)
          .filter((item) => item.isFinal)
          .map((item) => item[0].transcript)
          .join(" ")
          .trim();
        if (!text) return;
        s.mic = null;
        mic.abort();
        if (text.length > 600) {
          pause(s, "Please use a shorter reply.");
          return;
        }
        s.retries = 0;
        turn(s, text);
      };
      mic.onerror = (e) => {
        if (s.mic !== mic || e.error === "no-speech") return;
        if (["network", "aborted"].includes(e.error) && s.retries < 3) {
          stopMedia(s);
          setPhase("recovering");
          s.timer = setTimeout(() => listen(s), 400 * 2 ** s.retries++);
          return;
        }
        pause(
          s,
          e.error === "not-allowed"
            ? "Allow microphone access and resume, or type below."
            : "Voice input stopped. Resume the microphone or type below.",
        );
      };
      mic.onend = () => {
        if (s.mic !== mic) return;
        s.mic = null;
        if (Date.now() - s.lastMicEvent > 2000) s.retries = 0;
        s.timer = setTimeout(() => listen(s), 200);
      };
      mic.start();
    } catch {
      pause(
        s,
        "Could not start the microphone. Check browser permissions or type below.",
      );
    }
  }
  function listenForInterruption(s, reply) {
    if (
      !s.interruptions ||
      !s.voice ||
      !Recognition ||
      !s.speech ||
      s.data.done ||
      s.overlap ||
      s.mic
    )
      return;
    try {
      const mic = (s.overlap = new Recognition());
      mic.lang = s.language === "ur-PK" ? "ur-PK" : "en-PK";
      mic.interimResults = true;
      let interrupted = false;
      const recover = () => {
        if (s.overlap !== mic) return;
        stopInterruption(s);
        if (interrupted) listen(s);
      };
      mic.onresult = (event) => {
        if (s.overlap !== mic || s.closed || s.ending || s.pending) return;
        const results = Array.from(event.results);
        const text = results
          .map((item) => item[0].transcript)
          .join(" ")
          .trim();
        if (!text || text.length > 600 || !cutsIn(text, reply)) return;
        if (!interrupted) {
          interrupted = true;
          s.speech = null;
          clearTimeout(s.timer);
          synth.cancel();
          setPhase("listening");
          s.overlapTimer = setTimeout(recover, 8500);
        }
        if (results.every((item) => item.isFinal)) turn(s, text);
      };
      mic.onerror = recover;
      mic.onend = recover;
      mic.start();
    } catch {
      stopInterruption(s);
    }
  }

  function speak(s, reply) {
    const resume = () => {
      stopInterruption(s);
      if (s.closed || s.ending || s.data.done) return;
      listen(s);
    };
    if (!s.sound || !synth) {
      resume();
      return;
    }
    // Short utterances also let long service lists play on mobile browsers.
    const urdu = /[\u0600-\u06ff]/u.test(reply);
    const voices = synth.getVoices?.() || [];
    const voice =
      urdu && voices.find((v) => v.lang.toLowerCase().startsWith("ur"));
    if (urdu && voices.length && !voice) {
      warn(
        "No Urdu voice is installed. Read the reply above or switch to English for audio.",
      );
      resume();
      return;
    }
    const chunks = speechChunks(reply);
    const next = () => {
      const chunk = chunks.shift();
      const speech = (s.speech = new SpeechSynthesisUtterance(chunk));
      if (voice) speech.voice = voice;
      speech.lang = urdu ? "ur-PK" : "en-US";
      if (!s.data.done) setPhase("speaking");
      speech.onend = () => {
        if (s.speech !== speech) return;
        s.speech = null;
        clearTimeout(s.timer);
        if (chunks.length) next();
        else resume();
      };
      speech.onerror = () => {
        if (s.speech !== speech) return;
        s.speech = null;
        clearTimeout(s.timer);
        if (!s.data.done)
          warn("Playback interrupted. The reply is shown above.");
        resume();
      };
      s.timer = setTimeout(
        () => {
          if (s.speech === speech) {
            speech.onerror();
            synth.cancel();
          }
        },
        Math.max(8000, chunk.length * 115),
      );
      try {
        synth.speak(speech);
        listenForInterruption(s, reply);
      } catch {
        speech.onerror();
      }
    };
    next();
  }

  async function turn(s, text) {
    if (s.closed || s.pending || s.data?.done) return;
    stopMedia(s);
    s.lastInput = Date.now();
    setRemaining(null);
    s.pending = true;
    warn("");
    setPhase(s.ending ? "ending" : text ? "thinking" : "connecting");
    try {
      const data = await api(
        text ? base + "/" + s.data.id : base + (guest ? "/start" : ""),
        "POST",
        text
          ? {
              turn: s.data.turn,
              text,
              hands_free: s.voice,
              language: s.language,
            }
          : undefined,
        AbortSignal.timeout(15000),
      );
      s.pending = false;
      s.data = data;
      if (s.closed) {
        if (!data.done)
          api(
            base + "/" + data.id,
            "POST",
            { turn: data.turn, text: "end call" },
            undefined,
            true,
          ).catch(() => {});
        return;
      }
      write("");
      setMessages((old) => [
        ...old.slice(-100),
        ...(text
          ? [
              {
                role: "Caller",
                text,
                intent: data.intent,
                prediction: data.prediction,
              },
            ]
          : []),
        { role: "AI", text: data.reply, source: data.source },
      ]);
      if (s.ending && !data.done) {
        turn(s, "end call");
        return;
      }
      if (data.done) {
        setPhase("ended");
        setEnabled(false);
        query.removeQueries({ queryKey: ["calls"], type: "inactive" });
        query.invalidateQueries({ queryKey: ["calls"] });
        if (!guest) query.invalidateQueries();
      }
      if (!s.ending) speak(s, data.reply);
    } catch (e) {
      s.pending = false;
      if (s.closed) return;
      s.ending = false;
      pause(s, e.message + " Check the last response before retrying.");
      if (
        !s.data ||
        e.name === "TimeoutError" ||
        e.status === 409 ||
        e.status === 404
      ) {
        s.closed = true;
        setPhase(s.data ? "ended" : "idle");
      }
    }
  }

  function begin() {
    onStart?.();
    disconnect(current.current);
    const s = (current.current = {
      voice: Boolean(Recognition),
      interruptions,
      sound,
      language,
      retries: 0,
      started: Date.now(),
      lastInput: Date.now(),
    });
    setRemaining(null);
    setElapsed(0);
    setEnabled(s.voice);
    setMessages([]);
    write("");
    turn(s);
  }
  function end(s) {
    if (!s || s.closed || s.ending || s.data?.done) return;
    s.ending = true;
    stopMedia(s);
    setPhase("ending");
    if (!s.pending) turn(s, "end call");
  }
  function toggleMic() {
    const s = current.current;
    if (s.voice) {
      pause(s);
      return;
    }
    warn("");
    s.voice = true;
    s.retries = 0;
    setEnabled(true);
    if (!s.pending && !s.speech) listen(s);
  }
  function toggleSound() {
    const s = current.current;
    setSound(!sound);
    if (!s) return;
    s.sound = !sound;
    if (s.speech) {
      stopMedia(s);
      listen(s);
    }
  }
  return (
    <>
      <section className="browser-call" aria-label="Browser call">
        {phase === "idle" && (
          <p className="bc-note">
            Start a hands-free call for appointments. Allow the microphone once
            and speak after each reply, or use Speak now to interrupt. Calls are
            transcribed and saved. Your browser may send speech to its voice
            service. Groq may process filtered clinic questions and small talk.
          </p>
        )}
        {phase !== "idle" && (
          <div className="bc-status" role="status" data-phase={phase}>
            <AudioLines size={19} />
            {labels[phase]}{" "}
            <span className="bc-clock">
              {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")}
            </span>
          </div>
        )}
        {!active && Recognition && synth && (
          <label className="bc-interrupt">
            <input
              type="checkbox"
              checked={interruptions}
              onChange={(event) => setInterruptions(event.target.checked)}
            />
            <span>
              Interrupt by voice <small>Use headphones to prevent echo</small>
            </span>
          </label>
        )}
        {active && remaining !== null && (
          <p role="status">
            Idle call ends in {remaining}s. Speak or send a message to continue.
          </p>
        )}
        {messages.length > 0 && (
          <div ref={log}>
            {messages.length > 100 && (
              <small>
                Showing the most recent 100 messages. The full transcript is
                saved.
              </small>
            )}
            <Transcript
              messages={messages.length > 100 ? messages.slice(-100) : messages}
            />
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        {phase === "ended" && (
          <p className="bc-note">
            Call ended. If an appointment was booked, keep the reference from
            the last reply; quote it to change or cancel. Start a new call
            for anything else.
          </p>
        )}
        {!Recognition && (
          <p className="bc-note">
            Voice recognition is unavailable here. You can type during the call.
          </p>
        )}
        {active && (
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              if (!busy && draft.trim()) turn(current.current, draft.trim());
            }}
          >
            <input
              aria-label="Caller message"
              maxLength={600}
              placeholder="Or type a reply…"
              disabled={busy}
              value={draft}
              onChange={(e) => {
                if (enabled) pause(current.current);
                write(e.target.value);
              }}
            />
            <button
              className="primary"
              aria-label="Send"
              disabled={busy || !draft.trim()}
            >
              <Send size={17} />
            </button>
          </form>
        )}
        <div className="bc-controls">
          {(!active || Recognition) && (
            <select
              aria-label="Speech language"
              value={language}
              disabled={busy}
              onChange={(e) => {
                const value = e.target.value;
                chooseLanguage(value);
                const s = current.current;
                if (active && s) {
                  s.language = value;
                  if (s.voice) {
                    stopMedia(s);
                    listen(s);
                  }
                }
              }}
            >
              <option value="en-PK">English / Mixed</option>
              <option value="ur-PK">Urdu</option>
            </select>
          )}
          {phase === "speaking" && enabled && (
            <button
              className="secondary"
              onClick={() => {
                const s = current.current;
                stopMedia(s);
                listen(s);
              }}
            >
              Speak now
            </button>
          )}
          {!active && (
            <button className="primary" onClick={begin}>
              <Phone size={17} />
              {phase === "ended" ? "New call" : "Start call"}
            </button>
          )}
          {active && Recognition && (
            <button className="secondary" disabled={busy} onClick={toggleMic}>
              {enabled ? <MicOff size={16} /> : <Mic size={16} />}
              {enabled ? "Pause mic" : "Resume mic"}
            </button>
          )}
          {active && synth && (
            <button
              className="secondary"
              disabled={busy}
              aria-pressed={sound}
              onClick={toggleSound}
            >
              {sound ? <Volume2 size={16} /> : <VolumeX size={16} />}Audio{" "}
              {sound ? "on" : "off"}
            </button>
          )}
          {active && (
            <button
              className="danger"
              disabled={phase === "ending"}
              onClick={() => end(current.current)}
            >
              <PhoneOff size={16} />
              End call
            </button>
          )}
          {guest && phase === "ended" && (
            <button
              className="secondary"
              onClick={() => {
                disconnect(current.current);
                setMessages([]);
                setPhase("idle");
              }}
            >
              Back to questions
            </button>
          )}
        </div>
      </section>
      {phase === "idle" && children}
    </>
  );
}
