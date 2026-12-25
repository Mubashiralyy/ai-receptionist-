import { useState } from "react";
import { BarChart3, Download, RefreshCw } from "lucide-react";
import {
  LineChart,
  Line,
  ResponsiveContainer,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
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
            "Mean absolute error",
            r.test.mae.toFixed(2),
            "Bookings per day · test",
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
      <p className="notice">
        Training used {amount(r.split_rows.train)} of {amount(r.rows)} synthetic
        bookings. The remaining records were reserved for validation and
        testing. Forecasts count non-cancelled appointments, including no-shows.
        Scheduled counts come from the clinic calendar. Unmet requests are
        excluded.
      </p>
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
      <article className="panel pad">
        <h2>Actual vs predicted bookings</h2>
        <p>
          Held-out synthetic records · {r.splits.test.from} to{" "}
          {r.splits.test.to}
        </p>
        <div className="forecast-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={r.history}
              margin={{ right: 12, left: -20, top: 12 }}
            >
              <CartesianGrid
                vertical={false}
                stroke="#dce6ed"
                strokeDasharray="4 4"
              />
              <XAxis
                dataKey="date"
                minTickGap={22}
                tickFormatter={(d) => dateLabel(d)}
                tickLine={false}
                fontSize={11}
              />
              <YAxis tickLine={false} axisLine={false} fontSize={11} />
              <Tooltip labelFormatter={(d) => dateLabel(d, true)} />
              <Legend />
              <Line
                name="Actual"
                dataKey="actual"
                stroke="#147865"
                dot={false}
                strokeWidth={2}
                isAnimationActive={false}
              />
              <Line
                name="Predicted"
                dataKey="predicted"
                stroke="#475cc3"
                dot={false}
                strokeWidth={2}
                strokeDasharray="5 3"
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </article>
      <div className="forecast-grid">
        <article className="panel pad">
          <h2>Model comparison</h2>
          <p>
            Selected by lowest validation MAE, then evaluated on the final{" "}
            {r.splits.test.days} days.
          </p>
          <div className="tableWrap">
            <table>
              <thead>
                <tr>
                  <th>Validation</th>
                  <th>MAE</th>
                  <th>RMSE</th>
                  <th>R²</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(r.validation).map(([name, m]) => (
                  <tr key={name}>
                    <td>
                      {name}
                      {name === r.selected ? " ✓" : ""}
                    </td>
                    <td>{m.mae.toFixed(2)}</td>
                    <td>{m.rmse.toFixed(2)}</td>
                    <td>{m.r2.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            <b>{r.selected} test results</b>
          </p>
          <p>
            MAE {r.test.mae.toFixed(2)} · RMSE {r.test.rmse.toFixed(2)} · R²{" "}
            {r.test.r2.toFixed(3)}
          </p>
          <small>
            {r.version} · {r.test.department_mae.toFixed(2)} average absolute
            error per department per day
          </small>
        </article>
        <article className="panel pad">
          <div className="forecast-intro">
            <h2>Booking history</h2>
            <a className="secondary" href="/api/lab/demand/dataset" download>
              <Download size={15} /> CSV
            </a>
          </div>
          <p>Synthetic appointments · split by visit date</p>
          {Object.entries(r.splits).map(([key, s]) => (
            <div key={key} className="split-line">
              <b>{key}</b>
              <span>{amount(r.split_rows[key])} records</span>
              <small>
                {s.from} – {s.to} · {s.days} days
              </small>
            </div>
          ))}
          <p>Busiest start times in training</p>
          <small>
            {r.peak_times
              .slice(0, 3)
              .map(([hour, n]) => hour + " (" + amount(n) + ")")
              .join(" · ")}
          </small>
        </article>
      </div>
    </div>
  );
}
