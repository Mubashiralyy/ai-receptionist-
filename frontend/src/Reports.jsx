import { useQuery } from "@tanstack/react-query";
import { Activity, Download } from "lucide-react";
import { api, Load, useData, label, percent } from "./ui";
import "./reports.css";

const ms = (n) => (n == null ? "—" : Math.round(n) + " ms");
const fraction = (n, d) => (d ? percent(n / d) : "—");
function download(r) {
  const rows = [
    ["Metric", "Value"],
    ...Object.entries(r).filter(([k]) => k !== "topics"),
    ["Topic", "Turns"],
    ...r.topics.map((t) => [t.topic, t.n]),
  ];
  const blob = new Blob([rows.map((row) => row.join(",")).join("\r\n")], {
    type: "text/csv;charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "clinic-calls-" + r.since + ".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function Bars({ items }) {
  const max = Math.max(...items.map(([, n]) => n), 1);
  return (
    <div className="report-bars">
      {items.map(([name, n]) => (
        <div key={name}>
          <span>{name}</span>
          <meter value={n} max={max} />
          <b>{n.toLocaleString()}</b>
        </div>
      ))}
    </div>
  );
}

export function Performance({ days }) {
  const q = useData("insights?days=" + days);
  const live = useQuery({
    queryKey: ["insights/live"],
    queryFn: ({ signal }) => api("insights/live", "GET", undefined, signal),
    refetchInterval: 5000,
    retry: false,
  });
  return (
    <article className="panel pad report">
      <div className="report-header">
        <h2>Call performance</h2>
        <span
          className="report-live"
          title="Open sessions refreshed every five seconds"
        >
          <Activity size={16} />
          {live.data && !live.isError
            ? live.data.telephone +
              " phone · " +
              live.data.browser +
              " browser sessions open"
            : "Live counts unavailable"}
        </span>
        <button
          className="secondary"
          onClick={() => download(q.data)}
          disabled={!q.data}
        >
          <Download size={15} />
          Download CSV
        </button>
      </div>
      <Load query={q}>
        {(r) => (
          <>
            <div className="report-metrics">
              {[
                [
                  "Task completion",
                  fraction(r.completed, r.closed),
                  r.completed + " of " + r.closed + " closed calls",
                ],
                [
                  "Booking conversion",
                  fraction(r.booked, r.closed),
                  r.appointments + " appointments in " + r.booked + " calls",
                ],
                [
                  "Backend average",
                  ms(r.mean_ms),
                  r.samples + " turns · P95 " + ms(r.p95_ms),
                ],
                [
                  "Phone audio average",
                  ms(r.audio_ms),
                  r.audio_samples + " replies · P95 " + ms(r.p95_audio_ms),
                ],
              ].map(([name, value, note]) => (
                <div key={name}>
                  <span>{name}</span>
                  <strong>{value}</strong>
                  <small>{note}</small>
                </div>
              ))}
            </div>
            <details>
              <summary>Frequent requests and unsuccessful calls</summary>
              <div className="report-split">
                <div>
                  <h3>Most common requests</h3>
                  {r.topics.length ? (
                    <Bars items={r.topics.map((t) => [label(t.topic), t.n])} />
                  ) : (
                    <p>No classified requests in this period.</p>
                  )}
                </div>
                <div>
                  <h3>Calls to review</h3>
                  <Bars
                    items={[
                      ["Expired or inactive", r.expired],
                      ["Change declined", r.declined],
                      ["Escalated", r.escalated],
                    ]}
                  />
                </div>
              </div>
              <p>
                Completed tasks include bookings, changes, cancellations and
                saved messages. Both rates use all closed or timed-out sessions,
                including information calls. Review categories may overlap.
              </p>
              <p>
                Backend timing ends before database save. Phone timing runs from
                transcript receipt to audio release for playback, recorded with
                the following turn. It excludes speech recognition and the
                carrier. P95 is the 95th percentile. A dash means no samples.
              </p>
            </details>
          </>
        )}
      </Load>
    </article>
  );
}
