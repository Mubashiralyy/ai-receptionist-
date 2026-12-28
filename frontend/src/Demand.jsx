import { useState } from "react";
import { BarChart3, Download, RefreshCw } from "lucide-react";
import { Load, useData } from "./ui";

const dateLabel = (iso, withDay = false) =>
  new Date(iso + "T12:00:00").toLocaleDateString("en-GB", {
    weekday: withDay ? "short" : undefined,
    day: "numeric",
    month: "short",
  });
const amount = (n) => n.toLocaleString("en-US");
export default function Demand() {
  const q = useData("lab/demand");
  return (
    <Load query={q}>
      {(data) => (
        <Forecast
          {...data}
          refresh={() => q.refetch()}
          fetching={q.isFetching}
        />
      )}
    </Load>
  );
}
function Forecast({
  days,
  departments,
  unmodeled,
  report: r,
  refresh,
  fetching,
}) {
  const [day, select] = useState("");
  const chosen = days.find((d) => d.date === day);
  const mix = Object.entries(chosen?.departments || departments).sort(
    (a, b) => b[1] - a[1],
  );
  const max = Math.max(1, ...mix.map(([, n]) => n));
  const peak = days.reduce((a, b) => (a.forecast >= b.forecast ? a : b));
  const sum = (k) => days.reduce((a, d) => a + d[k], 0);
  const scale = Math.max(1, ...days.map((d) => Math.max(d.forecast, d.booked)));
  return (
    <div className="demand-view">
      <section className="forecast-intro">
        <div>
          <h2>Next seven days</h2>
          <p>
            {dateLabel(days[0].date)} – {dateLabel(days.at(-1).date)} · Pakistan
            time
          </p>
        </div>
        <button className="secondary" disabled={fetching} onClick={refresh}>
          <RefreshCw size={16} /> Refresh bookings
        </button>
      </section>
      <div className="stats">
        {[
          ["Expected bookings", amount(sum("forecast")), "Model estimate"],
          ["Already scheduled", amount(sum("booked")), "Clinic calendar"],
          [
            "Highest forecast",
            peak.forecast ? dateLabel(peak.date, true) : "—",
            peak.forecast + " appointments",
          ],
          [
            "Average daily error",
            r.test.mae.toFixed(2),
            "Bookings/day over " + r.splits.test.days + " held-out test days",
          ],
        ].map(([title, value, detail]) => (
          <div key={title} className="panel metric">
            <div>
              {title}
              <b>{value}</b>
              <small>{detail}</small>
            </div>
          </div>
        ))}
      </div>
      {unmodeled.length > 0 && (
        <p className="notice">Forecasts exclude {unmodeled.join(", ")}.</p>
      )}
      <div className="forecast-grid">
        <article className="panel pad">
          <h2>Daily volume</h2>
          <div className="forecast-key">
            <span>Forecast</span>
            <span>Scheduled</span>
          </div>
          {days.map((d) => (
            <button
              key={d.date}
              className="day-row"
              aria-pressed={d.date === day}
              onClick={() => select(day === d.date ? "" : d.date)}
            >
              <span>{dateLabel(d.date, true)}</span>
              <span className="day-bars">
                <i style={{ width: (100 * d.forecast) / scale + "%" }} />
                <i style={{ width: (100 * d.booked) / scale + "%" }} />
              </span>
              <span>
                <strong>{d.forecast}</strong> / {d.booked}
              </span>
            </button>
          ))}
          <small>Select a day to view its department estimates.</small>
        </article>
        <article className="panel pad">
          <div className="forecast-intro">
            <h2>By department</h2>
            {chosen ? (
              <button className="secondary" onClick={() => select("")}>
                All week
              </button>
            ) : (
              <BarChart3 size={18} />
            )}
          </div>
          <small>{chosen ? dateLabel(day, true) : "Seven-day forecast"}</small>
          {mix.map(([name, n]) => (
            <div className="dept-row" key={name}>
              <span>{name}</span>
              <div>
                <i style={{ width: (100 * n) / max + "%" }} />
              </div>
              <strong>{n}</strong>
            </div>
          ))}
        </article>
      </div>

      <div className="forecast-intro">
        <small>
          {r.selected} trained on {amount(r.split_rows.train)} synthetic
          bookings. Scheduled visits come from the clinic calendar.
        </small>
        <a className="secondary" href="/api/lab/demand/dataset" download>
          <Download size={15} /> Dataset CSV
        </a>
      </div>
      <details className="panel pad">
        <summary>Training data and retraining</summary>
        <p>
          Dataset: {amount(r.rows)} synthetic appointment rows. Train{" "}
          {amount(r.split_rows.train)} rows ({r.splits.train.days} days,{" "}
          {r.splits.train.from} to {r.splits.train.to}) · validation{" "}
          {amount(r.split_rows.validation)} rows ({r.splits.validation.days}{" "}
          days) · test {amount(r.split_rows.test)} rows ({r.splits.test.days}{" "}
          days). Held-out test error: MAE {r.test.mae.toFixed(2)}, RMSE{" "}
          {r.test.rmse.toFixed(2)}, R² {r.test.r2.toFixed(3)} bookings per
          day. The data is synthetic, so real clinic demand will differ.
        </p>
        <p>
          To retrain on a bigger synthetic history, regenerate or extend the
          dataset, then run locally from the project folder:
        </p>
        <pre>{".\\.venv\\Scripts\\python.exe -m ml.training.demand"}</pre>
        <p>
          The model is never retrained on staff or patient records; the
          calendar comparison above updates live from current bookings.
        </p>
      </details>
    </div>
  );
}
