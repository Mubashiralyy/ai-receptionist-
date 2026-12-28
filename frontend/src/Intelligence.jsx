import { useState, lazy, Suspense } from "react";
import "./demand.css";
import BrowserCall from "./BrowserCall";
import { FlaskConical, Database, AlertTriangle } from "lucide-react";
import {
  Page,
  Load,
  useData,
  Table,
  useApp,
  Badge,
  Modal,
  api,
  clock,
  dateText,
  percent,
  label,
  Submit,
} from "./ui";
const Demand = lazy(() => import("./Demand"));
function ModelTabs({ forecast, change }) {
  return (
    <nav className="model-tabs" aria-label="Models">
      <button aria-pressed={!forecast} onClick={() => change(false)}>
        Intent classification
      </button>
      <button aria-pressed={forecast} onClick={() => change(true)}>
        Appointment demand
      </button>
    </nav>
  );
}
function Transcript({ messages }) {
  return (
    <div className="messages">
      {messages.map((m, i) => (
        <article key={i} className={m.role === "Caller" ? "mine" : ""}>
          <small>
            {m.role}
            {m.prediction
              ? " · ML · " +
                label(m.prediction.intent) +
                " · " +
                percent(m.prediction.confidence)
              : ""}
            {m.intent && m.intent !== m.prediction?.intent
              ? " · " + label(m.intent)
              : ""}
            {m.source === "Groq" || m.source === "Deepgram"
              ? " · " + m.source + " wording"
              : m.source === "Local"
                ? " · Clinic reply"
                : ""}
          </small>
          {m.text}
        </article>
      ))}
    </div>
  );
}
export function Calls() {
  const q = useData("calls"),
    [selectedId, pick] = useState(null),
    [channel, set] = useState(""),
    [todo, review] = useState(false);
  const { save, busy } = useApp();
  const item = q.data?.find((call) => call.id === selectedId);
  return (
    <Page
      title="Call history"
      sub="Review transcripts, saved messages and escalations."
    >
      <Load query={q}>
        {(data) => (
          <Table
            data={data
              .filter(
                (r) =>
                  (!channel || channel === r.channel) &&
                  (!todo || (r.escalated && !r.resolved)),
              )
              .map((r) => ({
                ...r,
                contents: r.transcript.map((t) => t.text).join(" "),
              }))}
            placeholder="Search transcripts"
            filters={
              <>
                <select
                  value={channel}
                  aria-label="Channel"
                  onChange={(e) => set(e.target.value)}
                >
                  <option value="">All channels</option>
                  <option>Browser</option>
                  <option>Telephone</option>
                </select>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={todo}
                    onChange={(e) => review(e.target.checked)}
                  />
                  Needs review
                </label>
              </>
            }
            columns={[
              [
                "started",
                "Started",
                (r) => dateText(r.started) + " · " + clock(r.started),
              ],
              ["channel", "Channel"],
              ["seconds", "Duration", (r) => r.seconds + " s"],
              ["outcome", "Outcome", (r) => <Badge>{r.outcome}</Badge>],
              [
                "escalated",
                "Staff review",
                (r) =>
                  r.resolved ? "Reviewed" : r.escalated ? "Pending" : "—",
              ],
              [
                "$read",
                "",
                (r) => (
                  <button className="textBtn" onClick={() => pick(r.id)}>
                    Transcript
                  </button>
                ),
              ],
            ]}
          />
        )}
      </Load>
      {item && (
        <Modal title={item.channel + " call"} close={() => pick(null)}>
          {item.message && <p className="notice">{item.message}</p>}
          <Transcript messages={item.transcript} />
          {item.escalated && !item.resolved && (
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                save(
                  "calls/" + item.id + "/resolve",
                  "PATCH",
                  null,
                  "Marked reviewed",
                  () => pick(null),
                )
              }
            >
              Mark reviewed
            </button>
          )}
        </Modal>
      )}
    </Page>
  );
}
export function Console() {
  return (
    <Page
      title="Voice console"
      sub="Browser calls · Confirmed bookings appear in Appointments."
    >
      <div className="dash">
        <div className="panel conversation">
          <div className="panelHead">
            <h2>AI receptionist</h2>
          </div>
          <BrowserCall Transcript={Transcript} />
        </div>
        <article className="panel pad">
          <h2>Try saying</h2>
          <p>“I’d like to book an appointment.”</p>
          <p>“I have a toothache. Monday morning works for me.”</p>
          <p>“How much is the consultation?”</p>
          <p>
            Choose a time by saying “first” or “second”. Review the details
            before saying “yes”. Say “start over” to clear your request.
          </p>
          <h2>Call privacy</h2>
          <p>
            Keep the reason brief. Give only the details needed for scheduling.
            The clinic saves transcripts. Groq receives fixed wording prompts
            without your transcript.
          </p>
          <p className="notice">
            For scheduling and clinic information only. For emergencies contact
            local emergency services immediately.
          </p>
        </article>
      </div>
    </Page>
  );
}
function Dataset({ close }) {
  const q = useData("lab/dataset");
  const [split, select] = useState("");
  const [intent, filter] = useState("");
  const [misses, toggle] = useState(false);
  return (
    <Modal title="Labeled dataset" close={close} wide>
      <Load query={q}>
        {({ examples, version }) => {
          const rows = examples.filter(
            (r) =>
              (!split || r.split === split) &&
              (!intent || r.label === intent) &&
              (!misses || (r.prediction && r.prediction !== r.label)),
          );
          return (
            <>
              <p className="mb-4">
                Model {version} · {examples.length.toLocaleString("en-US")}{" "}
                synthetic requests. Predictions are shown for held-out tests
                only. Original examples have no language annotation.
              </p>
              <Table
                data={rows}
                placeholder="Search examples"
                pageSize={7}
                filters={
                  <>
                    <select
                      aria-label="Dataset split"
                      value={split}
                      onChange={(e) => {
                        select(e.target.value);
                        if (["train", "validation"].includes(e.target.value))
                          toggle(false);
                      }}
                    >
                      <option value="">All splits</option>
                      {[...new Set(examples.map((r) => r.split))]
                        .sort()
                        .map((s) => (
                          <option key={s} value={s}>
                            {label(s)}
                          </option>
                        ))}
                    </select>
                    <select
                      aria-label="Intent label"
                      value={intent}
                      onChange={(e) => filter(e.target.value)}
                    >
                      <option value="">All intents</option>
                      {[...new Set(examples.map((r) => r.label))]
                        .sort()
                        .map((s) => (
                          <option key={s} value={s}>
                            {label(s)}
                          </option>
                        ))}
                    </select>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={misses}
                        onChange={(e) => {
                          toggle(e.target.checked);
                          if (["train", "validation"].includes(split))
                            select("");
                        }}
                      />
                      Errors only
                    </label>
                  </>
                }
                columns={[
                  [
                    "text",
                    "Labeled request",
                    (r) => (
                      <div className="wrap">
                        {r.text}
                        <small>{r.language}</small>
                      </div>
                    ),
                  ],
                  ["split", "Split", (r) => label(r.split)],
                  ["label", "Expected", (r) => label(r.label)],
                  [
                    "prediction",
                    "Prediction",
                    (r) =>
                      r.prediction ? (
                        <span
                          className={
                            r.label !== r.prediction ? "text-red-700" : ""
                          }
                        >
                          {label(r.prediction)}
                        </span>
                      ) : (
                        "—"
                      ),
                  ],
                ]}
              />
            </>
          );
        }}
      </Load>
    </Modal>
  );
}

export function Lab() {
  const [history, showHistory] = useState(false);
  const [dataset, browse] = useState(false);
  const [forecast, setForecast] = useState(false);
  const q = useData("lab"),
    [result, set] = useState(),
    [text, write] = useState(""),
    [busy, wait] = useState(false);
  const { save, admin, notify, busy: saving } = useApp();
  async function test(e) {
    e.preventDefault();
    wait(true);
    try {
      set(await api("lab", "POST", { text }));
      q.refetch();
    } catch (e) {
      notify({ message: e.message, error: true });
    } finally {
      wait(false);
    }
  }
  return (
    <Page
      title="ML laboratory"
      sub={
        forecast
          ? "Appointment forecasts and scheduled visits"
          : "Classify English and Roman Urdu requests using labeled synthetic data."
      }
      actions={
        !forecast && (
          <button className="primary" onClick={() => browse(true)}>
            <Database />
            Browse dataset
          </button>
        )
      }
    >
      <ModelTabs forecast={forecast} change={setForecast} />
      {forecast ? (
        <Suspense
          fallback={<div className="skeleton" aria-label="Loading forecast" />}
        >
          <Demand />
        </Suspense>
      ) : (
        <>
          {dataset && <Dataset close={() => browse(false)} />}
          <Load query={q}>
            {(m) => (
              <>
                <div className="stats">
                  {[
                    [
                      "Labeled examples",
                      m.size.toLocaleString("en-US"),
                      m.splits.train.toLocaleString("en-US") +
                        " train · " +
                        (m.splits.validation || 0).toLocaleString("en-US") +
                        " validation · " +
                        m.splits.test.toLocaleString("en-US") +
                        " test",
                    ],
                    [
                      "Test accuracy",
                      percent(m.report.accuracy),
                      m.results.test.correct +
                        " of " +
                        m.results.test.n +
                        " correct",
                    ],
                    [
                      "Macro F1 (test)",
                      percent(m.report["macro avg"]["f1-score"]),
                      m.labels.length +
                        " intent categories · Model " +
                        m.version,
                    ],
                    [
                      "Emergencies detected",
                      percent(m.emergency_recall),
                      m.results.test.emergencies -
                        m.results.test.missed +
                        " of " +
                        m.results.test.emergencies +
                        " test cases",
                    ],
                  ].map(([k, v, detail]) => (
                    <div className="metric panel" key={k}>
                      <div>
                        {k}
                        <b>{v}</b>
                        <small>{detail}</small>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="dash">
                  <article className="panel pad">
                    <h2>Test a request</h2>
                    <form onSubmit={test}>
                      <label>
                        Caller request
                        <textarea
                          required
                          placeholder="Can I move my appointment to Friday?"
                          maxLength={600}
                          value={text}
                          onChange={(e) => write(e.target.value)}
                        />
                      </label>
                      <Submit busy={busy}>
                        <FlaskConical />
                        Predict
                      </Submit>
                    </form>
                  </article>
                  <article className="panel pad">
                    <div className="forecast-intro">
                      <h2>Prediction</h2>
                      <button
                        className="secondary"
                        onClick={() => showHistory(true)}
                      >
                        Prediction history
                      </button>
                    </div>
                    {result ? (
                      <div className="summary" aria-live="polite">
                        <h2>{label(result.intent)}</h2>
                        <p>
                          {percent(result.confidence)} confidence · model{" "}
                          {result.model}
                        </p>
                        {result.alternatives?.length > 0 && (
                          <p>
                            Also considered:{" "}
                            {result.alternatives
                              .map(
                                (a) =>
                                  label(a.intent) +
                                  " " +
                                  percent(a.confidence),
                              )
                              .join(" · ")}
                          </p>
                        )}
                        {result.low && (
                          <p className="notice">
                            Low confidence. Ask a clarifying question.
                          </p>
                        )}
                      </div>
                    ) : (
                      <p>
                        Enter a request and select Predict to see the likely
                        intent and confidence.
                      </p>
                    )}
                    {m.results.test.missed > 0 && (
                      <p className="notice">
                        <AlertTriangle size={16} /> The classifier missed{" "}
                        {m.results.test.missed} of {m.results.test.emergencies}{" "}
                        emergency test cases. Calls also use separate safety
                        checks.
                      </p>
                    )}
                  </article>
                </div>
                <details className="panel pad">
                  <summary>Training data and retraining</summary>
                  <p>
                    Trained on {m.splits.train.toLocaleString("en-US")} of{" "}
                    {m.size.toLocaleString("en-US")} labeled synthetic
                    requests (English, Roman Urdu and mixed).{" "}
                    {(m.splits.validation || 0).toLocaleString("en-US")}{" "}
                    validation and {m.splits.test.toLocaleString("en-US")}{" "}
                    held-out test examples were never trained on; the accuracy
                    above is measured live on that test set. Synthetic data
                    means real-world accuracy will differ.
                  </p>
                  <p>
                    To grow the dataset, add new labeled examples to the
                    training data (keep the test set separate), then retrain
                    locally from the project folder:
                  </p>
                  <pre>
                    {".\\.venv\\Scripts\\python.exe -m ml.training.train\n" +
                      ".\\.venv\\Scripts\\python.exe -m ml.training.expand"}
                  </pre>
                  <p>
                    More varied Roman Urdu and misheard-speech examples help
                    most. Corrections saved in prediction history (
                    {m.usage?.predictions ?? 0} predictions,{" "}
                    {m.usage?.reviewed ?? 0} reviewed) do not retrain the
                    model by themselves.
                  </p>
                </details>
                {history && (
                  <Modal
                    title="Prediction history"
                    close={() => showHistory(false)}
                    wide
                  >
                    <p>
                      Reviews are kept separate from training and test scores.
                    </p>
                    <Table
                      data={m.history}
                      pageSize={5}
                      columns={[
                        [
                          "utterance",
                          "Request",
                          (r) => <div className="wrap">{r.utterance}</div>,
                        ],
                        [
                          "intent",
                          "Prediction",
                          (r) => (
                            <>
                              {label(r.intent)}
                              <small>{r.model}</small>
                            </>
                          ),
                        ],
                        ["confidence", "Score", (r) => percent(r.confidence)],
                        [
                          "$review",
                          "Human correction",
                          (r) =>
                            r.reviewed ? (
                              <Badge>
                                {"Reviewed · " + label(r.correction)}
                              </Badge>
                            ) : (
                              <div className="actions">
                                <select
                                  disabled={saving}
                                  aria-label="Correct intent"
                                  value={r.correction || ""}
                                  onChange={(e) =>
                                    save(
                                      "lab/" +
                                        r.id +
                                        "?label=" +
                                        e.target.value,
                                      "PATCH",
                                      null,
                                      "Submitted for review",
                                    )
                                  }
                                >
                                  <option disabled value="">
                                    Suggest label
                                  </option>
                                  {m.labels.map((l) => (
                                    <option value={l} key={l}>
                                      {label(l)}
                                    </option>
                                  ))}
                                </select>
                                {r.correction && admin && (
                                  <button
                                    disabled={saving}
                                    className="textBtn"
                                    onClick={() =>
                                      save(
                                        "lab/" +
                                          r.id +
                                          "?approve=true&label=" +
                                          r.correction,
                                        "PATCH",
                                        null,
                                        "Reviewed · training unchanged",
                                      )
                                    }
                                  >
                                    Approve
                                  </button>
                                )}
                              </div>
                            ),
                        ],
                      ]}
                    />
                  </Modal>
                )}
              </>
            )}
          </Load>
        </>
      )}
    </Page>
  );
}
