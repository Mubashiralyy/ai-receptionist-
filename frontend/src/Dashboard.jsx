import { Performance } from "./Reports";
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import {
  CalendarDays,
  Users,
  PhoneCall,
  Stethoscope,
  Plus,
  ArrowUpRight,
  Clock3,
  CalendarCheck2,
  Headset,
  Activity,
} from "lucide-react";
import {
  Page,
  Empty,
  useApp,
  useData,
  dayOf,
  shift,
  today,
  dateText,
  clock,
  percent,
  Badge,
  Person,
} from "./ui";
const colors = ["#0ca58c", "#5183e5", "#8ba6d4", "#f4b35d", "#ea7781"];
export default function Dashboard() {
  const { visits, patients, doctors, specs, open, admin, doctor, user } =
    useApp();
  const calls = useData("calls?summary=true", !doctor),
    lab = useData("lab", !doctor),
    audit = useData("audit", admin);
  const [days, range] = useState(7);
  const date = today(),
    start = shift(date, 1 - days);
  const period = (v) => dayOf(v) >= start && dayOf(v) <= date;
  const selected = visits.filter((v) => period(v.starts)),
    history = (calls.data || []).filter((c) => period(c.started));
  const future = visits.filter(
    (v) =>
      Date.parse(v.starts) > Date.now() &&
      ["Booked", "Confirmed"].includes(v.status),
  );
  const active = doctors.filter(
    (d) => d.active && (!doctor || d.id === user.doctor_id),
  );
  const stats = [
    [
      "Appointments",
      selected.length,
      CalendarDays,
      visits.filter((v) => dayOf(v.starts) === date).length + " today",
    ],
    [
      "Patients",
      patients.length,
      Users,
      doctor
        ? "In your care"
        : patients.filter((p) => period(p.registered)).length +
          " newly registered",
    ],
    [
      "Doctors",
      active.length,
      Stethoscope,
      "Of " + doctors.length + " on staff",
    ],
    [
      "AI calls",
      calls.data ? history.length : "—",
      PhoneCall,
      history.reduce((sum, c) => sum + c.bookings, 0) + " booked via AI",
    ],
  ];
  const chart = Array.from({ length: days }, (_, i) => {
    const d = shift(start, i);
    return {
      day: dateText(d, { day: "numeric", month: "short" }),
      Appointments: selected.filter((a) => dayOf(a.starts) === d).length,
      Calls: history.filter((c) => dayOf(c.started) === d).length,
    };
  });
  const mix = ["Completed", "Confirmed", "Booked", "Cancelled", "No-show"].map(
    (name, i) => ({
      name,
      value: selected.filter((v) => v.status === name).length,
      fill: colors[i],
    }),
  );
  const availability = active
    .map((d) => {
      const plan = d.schedule[(new Date(date).getUTCDay() + 6) % 7];
      const mins = Number(
        new Date()
          .toLocaleTimeString("en-GB", {
            timeZone: "Asia/Karachi",
            hour: "2-digit",
            minute: "2-digit",
          })
          .split(":")
          .reduce((a, b) => 60 * a + Number(b), 0),
      );
      let free = 0;
      if (plan && !d.leave_days.includes(date)) {
        for (let m = plan[0]; m + d.duration <= plan[1]; m += d.duration) {
          if (m <= mins || (m < plan[3] && m + d.duration > plan[2])) continue;
          const start = Date.parse(date + "T00:00:00+05:00") + 60000 * m;
          if (
            !visits.some(
              (v) =>
                v.doctor_id === d.id &&
                v.status !== "Cancelled" &&
                Date.parse(v.starts) < start + d.duration * 60000 &&
                Date.parse(v.ends) > start,
            )
          )
            free++;
        }
      }
      return { ...d, free };
    })
    .sort((a, b) => b.free - a.free);
  return (
    <Page
      title={doctor ? "My overview" : "Clinic overview"}
      sub={
        dateText(date, {
          weekday: "long",
          day: "numeric",
          month: "long",
          year: "numeric",
        }) + "  ·  Pakistan time"
      }
      actions={
        <>
          <label className="period">
            <CalendarDays />
            <select
              aria-label="Report period"
              value={days}
              onChange={(e) => range(+e.target.value)}
            >
              {[7, 14, 30].map((n) => (
                <option key={n} value={n}>
                  Last {n} days
                </option>
              ))}
            </select>
          </label>
          {!doctor && (
            <button className="primary" onClick={() => open({ type: "visit" })}>
              <Plus />
              New appointment
            </button>
          )}
        </>
      }
    >
      <div className="stats">
        {(doctor ? stats.slice(0, 2) : stats).map(([name, n, Icon, sub], i) => (
          <article key={name} className={"panel metric m" + i}>
            <div>
              <span>{name}</span>
              <b>{n}</b>
              <small>{sub}</small>
            </div>
            <div className="tile">
              <Icon />
            </div>
          </article>
        ))}
      </div>
      {!doctor && <Performance days={days} />}
      <div className="dash">
        <article className="panel">
          <div className="panelHead">
            <h2>Clinic activity</h2>
            <div className="legend">
              <i />
              Appointments{" "}
              {!doctor && (
                <>
                  <i />
                  AI calls
                </>
              )}
            </div>
          </div>
          {!selected.length && !history.length ? (
            <Empty text="No activity during this period" />
          ) : (
            <div className="chart">
              <ResponsiveContainer>
                <AreaChart
                  data={chart}
                  margin={{ left: -24, right: 12, top: 15, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="teal" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#12aa97" stopOpacity=".22" />
                      <stop
                        offset="100%"
                        stopColor="#12aa97"
                        stopOpacity=".01"
                      />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    stroke="#e7eef2"
                    vertical={false}
                    strokeDasharray="4 4"
                  />
                  <XAxis
                    dataKey="day"
                    minTickGap={15}
                    tickLine={false}
                    axisLine={false}
                    dy={8}
                  />
                  <YAxis
                    allowDecimals={false}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="Appointments"
                    fill="url(#teal)"
                    stroke="#099e8a"
                    strokeWidth={2.6}
                    dot={
                      days === 7
                        ? { r: 3, fill: "#fff", strokeWidth: 2 }
                        : false
                    }
                    isAnimationActive={false}
                  />
                  {!doctor && calls.data && (
                    <Area
                      type="monotone"
                      dataKey="Calls"
                      stroke="#5682e2"
                      strokeWidth={2.4}
                      fill="none"
                      isAnimationActive={false}
                    />
                  )}
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </article>
        <article className="panel">
          <div className="panelHead">
            <h2>Appointment status</h2>
          </div>
          {selected.length ? (
            <div className="breakdown">
              <div className="donut">
                <ResponsiveContainer>
                  <PieChart>
                    <Pie
                      data={mix}
                      dataKey="value"
                      innerRadius="70%"
                      outerRadius="96%"
                      startAngle={90}
                      endAngle={-270}
                      paddingAngle={1}
                      isAnimationActive={false}
                    >
                      {mix.map((m) => (
                        <Cell key={m.name} fill={m.fill} />
                      ))}
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
                <div>
                  <b>{selected.length}</b>
                  <small>Total visits</small>
                </div>
              </div>
              <div className="distribution">
                {mix.map((m) => (
                  <div key={m.name}>
                    <i style={{ background: m.fill }} />
                    {m.name}
                    <strong>{m.value}</strong>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <Empty />
          )}
        </article>
      </div>
      <div className="dash">
        <article className="panel">
          <div className="panelHead">
            <h2>Upcoming appointments</h2>
            <Link to="/appointments">
              View all <ArrowUpRight />
            </Link>
          </div>
          {future.length ? (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Patient</th>
                    <th>Doctor</th>
                    <th>Time</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {future.slice(0, 5).map((v) => (
                    <tr key={v.id}>
                      <td>
                        <Person name={v.patient} sub={"#" + v.id} />
                      </td>
                      <td>
                        Dr {v.doctor}
                        <small>{v.specialty}</small>
                      </td>
                      <td>
                        {clock(v.starts)}
                        <small>
                          {dateText(v.starts, {
                            month: "short",
                            day: "numeric",
                          })}
                        </small>
                      </td>
                      <td>
                        <Badge>{v.status}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty text="No upcoming visits" />
          )}
        </article>
        <article className="panel">
          <div className="panelHead">
            <h2>Doctor availability</h2>
            <Link to="/doctors">
              View all <ArrowUpRight />
            </Link>
          </div>
          <div className="list">
            <small>Remaining slots today</small>
            {availability.slice(0, 5).map((d) => (
              <div key={d.id}>
                <Person
                  name={d.name}
                  sub={specs.find((s) => s.id === d.specialty_id)?.name}
                />
                <Badge>{d.free ? d.free + " free" : "No slots"}</Badge>
              </div>
            ))}
            {!active.length && <Empty />}
          </div>
        </article>
      </div>
      <div className="dash">
        <article className="panel">
          <div className="panelHead">
            <h2>Visits by specialty</h2>
            <small>{visits.length} all-time visits</small>
          </div>
          <div className="bars">
            {specs.map((s) => {
              const count = selected.filter(
                (x) => x.specialty === s.name,
              ).length;
              return (
                <div key={s.id}>
                  {s.name}
                  <progress max={selected.length || 1} value={count} />
                  {count}
                </div>
              );
            })}
          </div>
        </article>
        {!doctor && (
          <article className="panel">
            <div className="panelHead">
              <h2>AI receptionist</h2>
              <Link to="/calls">
                Calls <ArrowUpRight />
              </Link>
            </div>
            <div className="list">
              <div>
                <span>All-time calls · AI handled</span>
                <strong>{calls.data?.length ?? "—"}</strong>
              </div>
              <div>
                <span>
                  <Headset /> Escalated calls
                </span>
                <strong>{history.filter((c) => c.escalated).length}</strong>
              </div>
              <div>
                <span>
                  <Clock3 /> Average duration
                </span>
                <strong>
                  {history.length
                    ? Math.round(
                        history.reduce((s, c) => s + c.seconds, 0) /
                          history.length,
                      ) + " s"
                    : "—"}
                </strong>
              </div>
              <div>
                <span>
                  <CalendarCheck2 /> Upcoming visits · all sources
                </span>
                <strong>{future.length}</strong>
              </div>
              <div>
                <span>
                  <Activity /> Intent macro F1
                </span>
                <Link to="/lab">
                  {lab.data
                    ? percent(lab.data.report["macro avg"]["f1-score"])
                    : "—"}
                </Link>
              </div>
              {history.slice(0, 3).map((c) => (
                <div key={c.id}>
                  {c.channel} · {clock(c.started)} <Badge>{c.outcome}</Badge>
                </div>
              ))}
              {!history.length && <small>No calls in this period</small>}
            </div>
          </article>
        )}
      </div>
      {admin && (
        <article className="panel">
          <div className="panelHead">
            <h2>Recent activity</h2>
            <Link to="/activity">
              Full log <ArrowUpRight />
            </Link>
          </div>
          <div className="list">
            {audit.data?.slice(0, 4).map((a) => (
              <div key={a.id}>
                <span>
                  {a.actor} · {a.action}
                </span>
                <small>
                  {dateText(a.created)} {clock(a.created)}
                </small>
              </div>
            ))}
          </div>
        </article>
      )}
    </Page>
  );
}
