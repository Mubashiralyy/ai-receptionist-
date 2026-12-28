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
  paused: "Microphone paused",
  ended: "Call ended",
  ending: "Ending call…",
};

// One active recognition or playback at a time. Detached callbacks are ignored,
// even if the browser delivers a late result after a pause, hangup or new call.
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
  const active = phase !== "idle" && phase !== "ended";
  const busy = ["connecting", "thinking", "ending"].includes(phase);

  function stopMedia(s) {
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
      mic.lang = "en-PK";
      mic.continuous = false;
      mic.interimResults = false;
      setPhase("listening");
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
        turn(s, text);
      };
      mic.onerror = (e) => {
        if (s.mic !== mic || e.error === "no-speech") return;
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
        if (Date.now() - s.lastInput > 75000) {
          end(s);
          return;
        }
        s.timer = setTimeout(() => listen(s), 350);
      };
      mic.start();
    } catch {
      pause(
        s,
        "Could not start the microphone. Check browser permissions or type below.",
      );
    }
  }
  function speak(s, reply) {
    const resume = () => {
      if (s.closed || s.ending || s.data.done) return;
      setPhase(s.voice ? "listening" : "paused");
      s.timer = setTimeout(() => listen(s), 220);
    };
    if (!s.sound || !synth) {
      resume();
      return;
    }
    const speech = (s.speech = new SpeechSynthesisUtterance(reply));
    speech.lang = "en-US";
    if (!s.data.done) setPhase("speaking");
    speech.onend = () => {
      if (s.speech !== speech) return;
      s.speech = null;
      clearTimeout(s.timer);
      resume();
    };
    speech.onerror = () => {
      if (s.speech !== speech) return;
      s.speech = null;
      clearTimeout(s.timer);
      if (!s.data.done)
        pause(
          s,
          "Voice playback stopped. Read the reply and resume, or type below.",
        );
    };
    s.timer = setTimeout(
      () => {
        if (s.speech === speech) {
          speech.onerror();
          synth.cancel();
        }
      },
      Math.max(16000, reply.length * 130),
    );
    try {
      synth.speak(speech);
    } catch {
      speech.onerror();
    }
  }

  async function turn(s, text) {
    if (s.closed || s.pending || s.data?.done) return;
    stopMedia(s);
    s.lastInput = Date.now();
    s.pending = true;
    warn("");
    setPhase(s.ending ? "ending" : text ? "thinking" : "connecting");
    try {
      const data = await api(
        text ? base + "/" + s.data.id : base + (guest ? "/start" : ""),
        "POST",
        text ? { turn: s.data.turn, text } : undefined,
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
        ...old,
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
        query.removeQueries({queryKey:["calls"], type:"inactive"});
        query.invalidateQueries({ queryKey: ["calls"] });
        if (!guest) query.invalidateQueries();
      }
      if (!s.ending) speak(s, data.reply);
    } catch (e) {
      s.pending = false;
      if (s.closed) return;
      s.ending = false;
      pause(s, e.message + " Check the last response before retrying.");
      if (!s.data) setPhase("idle");
    }
  }

  function begin() {
    onStart?.();
    disconnect(current.current);
    const s = (current.current = {
      voice: Boolean(Recognition),
      sound,
      lastInput: Date.now(),
    });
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
    s.lastInput = Date.now();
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
            and speak after each reply. Calls are transcribed and saved. Your
            browser may send speech to its voice service.
          </p>
        )}
        {phase !== "idle" && (
          <div className="bc-status" role="status" data-phase={phase}>
            <AudioLines size={19} />
            {labels[phase]}
          </div>
        )}
        {messages.length > 0 && (
          <div ref={log}>
            <Transcript messages={messages} />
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
