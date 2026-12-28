import { useState } from "react";
import {
  Plus,
  CalendarDays,
  List,
  ChevronRight,
  ChevronLeft,
} from "lucide-react";
import {
  useApp,
  Page,
  Table,
  Modal,
  Person,
  clock,
  dateText,
  dayOf,
  today,
  shift,
  Badge,
  useData,
  Load,
  Submit,
} from "./ui";
const statuses = ["Booked", "Confirmed", "Completed", "Cancelled", "No-show"];
export function Appointments() {
  const { visits, doctors, open, doctor } = useApp();
  const [day, setDay] = useState(""),
    [status, setStatus] = useState(""),
    [doc, setDoc] = useState(""),
    [calendar, toggle] = useState(false),
    [month, setMonth] = useState(today().slice(0, 7) + "-01");
  const first = shift(month, -(new Date(month).getUTCDay() + 6) % 7);
  const data = visits.filter(
    (v) => (!doc || v.doctor_id == doc) && (!status || v.status === status),
  );
  const visible = data.filter((v) => !day || dayOf(v.starts) === day);
  const ordered = [
    ...visible.filter((v) => new Date(v.starts) >= new Date()),
    ...visible.filter((v) => new Date(v.starts) < new Date()).reverse(),
  ];
  const filters = (
    <>
      <select
        value={doc}
        aria-label="Filter doctor"
        onChange={(e) => setDoc(e.target.value)}
      >
        <option value="">All doctors</option>
        {doctors.map((d) => (
          <option key={d.id} value={d.id}>
            {d.name}
          </option>
        ))}
      </select>
      <select
        aria-label="Filter status"
        value={status}
        onChange={(e) => setStatus(e.target.value)}
      >
        <option value="">All statuses</option>
        {statuses.map((s) => (
          <option key={s}>{s}</option>
        ))}
      </select>
      <input
        type="date"
        aria-label="Filter day"
        value={day}
        onChange={(e) => setDay(e.target.value)}
      />
      {day && <button onClick={() => setDay("")}>Clear date</button>}
    </>
  );
  return (
    <Page
      title="Appointments"
      sub="Manage visits and attendance in Pakistan time."
      actions={
        <>
          <button className="secondary" onClick={() => toggle(!calendar)}>
            {calendar ? (
              <>
                <List />
                List
              </>
            ) : (
              <>
                <CalendarDays />
                Calendar
              </>
            )}
          </button>
          {!doctor && (
            <button
              className="primary"
              onClick={() => open({ type: "visit", day })}
            >
              <Plus />
              New appointment
            </button>
          )}
        </>
      }
    >
      {calendar && (
        <article className="panel calendar">
          <div className="panelHead">
            <button
              aria-label="Previous month"
              onClick={() => setMonth(shift(month, -1).slice(0, 7) + "-01")}
            >
              <ChevronLeft />
            </button>
            <h2>{dateText(month, { month: "long", year: "numeric" })}</h2>
            <button
              aria-label="Next month"
              onClick={() => setMonth(shift(month, 32).slice(0, 7) + "-01")}
            >
              <ChevronRight />
            </button>
          </div>
          <div className="calgrid">
            {"Mon Tue Wed Thu Fri Sat Sun".split(" ").map((d) => (
              <strong key={d}>{d}</strong>
            ))}
            {Array.from({ length: 42 }, (_, i) => {
              const d = shift(first, i),
                n = data.filter((v) => dayOf(v.starts) === d).length;
              return (
                <button
                  key={d}
                  className={
                    (day === d ? "selected " : "") +
                    (d.slice(0, 7) !== month.slice(0, 7) ? "muted" : "")
                  }
                  onClick={() => setDay(d)}
                >
                  {d.slice(-2)}
                  {n > 0 && (
                    <small>
                      {n} <span>visits</span>
                    </small>
                  )}
                </button>
              );
            })}
          </div>
        </article>
      )}
      <Table
        key={day + doc + status}
        data={ordered}
        placeholder="Find a visit"
        filters={filters}
        columns={[
          [
            "patient",
            "Patient",
            (r) => (
              <Person
                name={r.patient}
                sub={"Visit #" + (r.voice_reference ?? r.id)}
              />
            ),
          ],
          [
            "doctor",
            "Doctor",
            (r) => (
              <>
                Dr {r.doctor}
                <small>{r.specialty}</small>
              </>
            ),
          ],
          [
            "starts",
            "Scheduled",
            (r) => (
              <>
                {dateText(r.starts)}
                <small>{clock(r.starts)}</small>
              </>
            ),
          ],
          ["source", "Source"],
          ["status", "Status", (r) => <Badge>{r.status}</Badge>],
          [
            "$manage",
            "",
            (r) => (
              <button
                className="textBtn"
                onClick={() => open({ type: "visit", visit: r })}
              >
                Details
              </button>
            ),
          ],
        ]}
      />
    </Page>
  );
}
export function VisitModal({ visit, patientId, doctorId, day }) {
  const { open, close, patients, doctors, save, busy, doctor } = useApp();
  const [p, patient] = useState(visit?.patient_id || patientId || ""),
    [d, choose] = useState(visit?.doctor_id || doctorId || ""),
    [date, set] = useState(day && day >= today() ? day : today()),
    [selected, pick] = useState(""),
    [move, reschedule] = useState(false),
    [id] = useState(() => crypto.randomUUID());
  const slots = useData(
    "slots?doctor=" + d + "&day=" + date + (p ? "&patient=" + p : ""),
    !!(d && date) && (!visit || move),
  );
  const active = (v) => v.active;
  function confirm(status) {
    const data = status ? { status } : { starts: selected };
    if (visit) data.expected = visit.starts;
    else Object.assign(data, { patient_id: +p, doctor_id: +d, request_id: id });
    open({
      type: "confirm",
      title: status
        ? "Mark visit " + status.toLowerCase() + "?"
        : visit
          ? "Confirm new time?"
          : "Confirm appointment?",
      body:
        patients.find((x) => x.id == p)?.name +
        " with Dr " +
        doctors.find((x) => x.id == d)?.name +
        " · " +
        dateText(selected || visit.starts) +
        " at " +
        clock(selected || visit.starts),
      action: () =>
        save(
          visit ? "appointments/" + visit.id : "appointments",
          visit ? "PATCH" : "POST",
          data,
          "Appointment saved",
        ),
    });
  }
  const editable = visit && ["Booked", "Confirmed"].includes(visit.status),
    future = visit && Date.parse(visit.starts) > Date.now();
  return (
    <Modal
      title={
        visit
          ? move
            ? "Reschedule appointment"
            : "Visit #" + (visit.voice_reference ?? visit.id)
          : "New appointment"
      }
      close={close}
    >
      {visit && !move ? (
        <>
          <Person name={visit.patient} sub={visit.specialty} />
          <div className="summary">
            <h2>Dr {visit.doctor}</h2>
            <p>
              {dateText(visit.starts)} · {clock(visit.starts)} to{" "}
              {clock(visit.ends)}
            </p>
            <p>
              {visit.source} · <Badge>{visit.status}</Badge>
            </p>
          </div>
          {editable && (
            <div className="actions">
              {!doctor && future && (
                <button className="secondary" onClick={() => reschedule(true)}>
                  Reschedule
                </button>
              )}
              {!doctor && (
                <button className="danger" onClick={() => confirm("Cancelled")}>
                  Cancel visit
                </button>
              )}
              {future ? (
                !doctor &&
                visit.status === "Booked" && (
                  <button
                    className="primary"
                    onClick={() => confirm("Confirmed")}
                  >
                    Confirm visit
                  </button>
                )
              ) : (
                <>
                  <button
                    className="secondary"
                    onClick={() => confirm("No-show")}
                  >
                    No-show
                  </button>
                  <button
                    className="primary"
                    onClick={() => confirm("Completed")}
                  >
                    Complete
                  </button>
                </>
              )}
            </div>
          )}
        </>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (selected) confirm();
          }}
        >
          <label>
            Patient
            <select
              aria-label="Patient"
              required
              disabled={move}
              value={p}
              onChange={(e) => {
                patient(e.target.value);
                pick("");
              }}
            >
              <option value="">Select patient</option>
              {patients.filter(active).map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} · #{v.id}
                </option>
              ))}
            </select>
          </label>
          {!visit && (
            <button
              type="button"
              className="textBtn"
              onClick={() =>
                open({ type: "record", table: "patients", booking: true })
              }
            >
              Register a new patient
            </button>
          )}
          <label>
            Doctor
            <select
              aria-label="Doctor"
              required
              disabled={move}
              value={d}
              onChange={(e) => {
                choose(e.target.value);
                pick("");
              }}
            >
              <option value="">Select doctor</option>
              {doctors.filter(active).map((v) => (
                <option key={v.id} value={v.id}>
                  Dr {v.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Date
            <input
              required
              type="date"
              min={today()}
              value={date}
              onChange={(e) => {
                set(e.target.value);
                pick("");
              }}
            />
          </label>
          {d && date && (
            <Load query={slots}>
              {(options) => (
                <div className="slots">
                  {options.length ? (
                    options.map((t) => (
                      <button
                        key={t}
                        type="button"
                        className={selected === t ? "selected" : ""}
                        onClick={() => pick(t)}
                      >
                        {clock(t)}
                      </button>
                    ))
                  ) : (
                    <p>No free slots. Choose a different day.</p>
                  )}
                </div>
              )}
            </Load>
          )}
          {selected && <Submit busy={busy}>Review appointment</Submit>}
        </form>
      )}
    </Modal>
  );
}
