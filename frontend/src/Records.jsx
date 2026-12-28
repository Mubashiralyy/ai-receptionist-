import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Plus, Trash2, CalendarPlus } from "lucide-react";
import {
  Page,
  Table,
  Modal,
  Person,
  Badge,
  useApp,
  dateText,
  clock,
  money,
  today,
  Submit,
  useData,
  Load,
  Empty,
} from "./ui";
const names = {
  patients: "Patient",
  doctors: "Doctor",
  specialties: "Specialty",
  services: "Service",
  faqs: "FAQ",
  users: "Staff account",
};
const week = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];
const hm = (m) =>
  String(Math.floor(m / 60)).padStart(2, "0") +
  ":" +
  String(m % 60).padStart(2, "0");
const minute = (t) => t.split(":").reduce((x, y) => x * 60 + Number(y), 0);
const defaultHours = () =>
  Object.fromEntries(week.map((_, i) => [i, [540, 1080, 780, 840]]));
export function Directory({ table }) {
  const { admin, doctor, patients, doctors, specs, open, visits } = useApp();
  const [params, set] = useSearchParams();
  const [filter, choose] = useState(""),
    [specialty, pick] = useState("");
  const docs = table === "doctors",
    can = admin || (!docs && !doctor);
  const data = (docs ? doctors : patients).map((x) => ({
    ...x,
    specialty: specs.find((s) => s.id === x.specialty_id)?.name,
    status: x.active === false ? "Inactive" : "Active",
  }));
  const item = data.find((x) => x.id == params.get("id"));
  const edit = (r) => {
    const row = (docs ? doctors : patients).find((x) => x.id === r?.id);
    set({});
    open({ type: "record", table, row });
  };
  const history = visits
    .filter((v) => v[docs ? "doctor_id" : "patient_id"] === item?.id)
    .reverse();
  return (
    <Page
      title={docs ? "Doctors" : "Patients"}
      sub={
        docs
          ? "Clinician profiles, working hours and leave."
          : "Registration details and appointment history."
      }
      actions={
        can && (
          <button className="primary" onClick={() => edit()}>
            <Plus />
            {docs ? "Add doctor" : "Register patient"}
          </button>
        )
      }
    >
      <Table
        data={data.filter(
          (x) =>
            (!filter || x.status === filter) &&
            (!specialty || x.specialty_id == specialty),
        )}
        placeholder={docs ? "Search doctors" : "Name, phone or ID"}
        filters={
          <>
            {docs && (
              <select
                aria-label="Specialty"
                value={specialty}
                onChange={(e) => pick(e.target.value)}
              >
                <option value="">All specialties</option>
                {specs.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            )}
            {(!doctor || docs) && (
              <select
                aria-label="Status"
                value={filter}
                onChange={(e) => choose(e.target.value)}
              >
                <option value="">All statuses</option>
                <option>Active</option>
                <option>Inactive</option>
              </select>
            )}
          </>
        }
        columns={[
          [
            "name",
            names[table],
            (x) => (
              <Person
                name={x.name}
                sub={docs ? x.qualifications : "Patient #" + x.id}
              />
            ),
          ],
          ...(docs
            ? [
                ["specialty", "Specialty"],
                ["fee", "Consultation", (x) => money(x.fee)],
                ["duration", "Duration", (x) => x.duration + " min"],
              ]
            : [
                [
                  "dob",
                  "Age or birth date",
                  (x) =>
                    x.dob
                      ? dateText(x.dob)
                      : x.reported_age + " years · " + dateText(x.age_on),
                ],
                ...(!doctor
                  ? [
                      ["phone", "Phone"],
                      [
                        "registered",
                        "Registered",
                        (x) => dateText(x.registered),
                      ],
                    ]
                  : []),
              ]),
          ...(!doctor || docs
            ? [["status", "Status", (x) => <Badge>{x.status}</Badge>]]
            : []),
          [
            "$view",
            "",
            (x) => (
              <button className="textBtn" onClick={() => set({ id: x.id })}>
                View profile
              </button>
            ),
          ],
        ]}
      />
      {item && (
        <Modal title={names[table] + " profile"} close={() => set({})}>
          <Person
            name={item.name}
            sub={docs ? item.specialty : "Patient #" + item.id}
          />
          <div className="summary">
            {docs ? (
              <>
                <strong>
                  {item.qualifications} · {item.experience} years
                </strong>
                <p>
                  {money(item.fee)} · {item.duration} minutes
                </p>
                {week.map((n, i) => {
                  const a = item.schedule[i];
                  return (
                    <p key={n}>
                      {n} ·{" "}
                      {a
                        ? hm(a[0]) +
                          " – " +
                          hm(a[1]) +
                          (a[3]
                            ? " · Break " + hm(a[2]) + " – " + hm(a[3])
                            : "")
                        : "Off"}
                    </p>
                  );
                })}
                <p>Leave · {item.leave_days.join(", ") || "None"}</p>
              </>
            ) : (
              <>
                <p>
                  {item.dob
                    ? "Born " + dateText(item.dob)
                    : "Age " +
                      item.reported_age +
                      " on " +
                      dateText(item.age_on)}{" "}
                  · {item.gender || "Unspecified"}
                </p>
                <p>
                  {item.phone} {item.email}
                </p>
                <p>{item.address}</p>
              </>
            )}
          </div>
          <div className="actions">
            {can && (
              <button className="secondary" onClick={() => edit(item)}>
                Edit profile
              </button>
            )}
            {!doctor && item.active && (
              <button
                className="primary"
                onClick={() => {
                  set({});
                  open({
                    type: "visit",
                    [docs ? "doctorId" : "patientId"]: item.id,
                  });
                }}
              >
                <CalendarPlus />
                Book visit
              </button>
            )}
          </div>
          <h2 className="mt-6">Appointment history</h2>
          <div className="list">
            {history.map((v) => (
              <div key={v.id}>
                <span>
                  {docs ? v.patient : v.doctor}
                  <small>
                    {dateText(v.starts)} · {clock(v.starts)}
                  </small>
                </span>
                <Badge>{v.status}</Badge>
              </div>
            ))}
            {!history.length && <Empty />}
          </div>
        </Modal>
      )}
    </Page>
  );
}
export function RecordModal({ table, row, booking }) {
  const { save, busy, close, specs, doctors, open } = useApp();
  const [hours, set] = useState(row?.schedule || defaultHours),
    [leave, days] = useState(row?.leave_days || []),
    [role, assign] = useState("Receptionist");
  const docs = table === "doctors",
    patients = table === "patients",
    users = table === "users";
  const accounts = useData("users", users);
  const linked = new Set(
    (accounts.data || []).map((x) => x.doctor_id).filter(Boolean),
  );
  const unlinked = doctors.filter((x) => x.active && !linked.has(x.id));
  function submit(e) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    if (docs) Object.assign(data, { schedule: hours, leave_days: leave });
    if (patients && !data.email) data.email = null;
    const path = users
      ? "users"
      : "records/" + table + (row ? "/" + row.id : "");
    const commit = () =>
      save(
        path,
        row ? "PUT" : "POST",
        data,
        names[table] + " saved",
        booking ? (r) => open({ type: "visit", patientId: r.id }) : null,
      );
    if (row?.active && data.active === "false")
      open({
        type: "confirm",
        title: "Deactivate " + row.name + "?",
        body: "Historical records will remain available.",
        action: commit,
      });
    else commit();
  }
  function field(key, name, type = "text", required = true, props = {}) {
    return (
      <label>
        {name}
        <input
          type={type}
          name={key}
          defaultValue={row?.[key] ?? undefined}
          required={required}
          {...props}
        />
      </label>
    );
  }
  return (
    <Modal
      wide={docs}
      title={(row ? "Edit " : "Add ") + names[table].toLowerCase()}
      close={close}
    >
      <form onSubmit={submit}>
        {table === "faqs" ? (
          <>
            {field("question", "Question", "text", true, {
              readOnly: [
                "What is your contact number?",
                "What are your opening hours?",
              ].includes(row?.question),
            })}
            <label>
              Answer
              {row?.question === "What is your contact number?" ? (
                <>
                  <input
                    name="answer"
                    type="tel"
                    required
                    defaultValue={row.answer.startsWith("+") ? row.answer : ""}
                    pattern={String.raw`\+[1-9](?:[ \(\)\-]*[0-9]){7,14}`}
                  />
                  <small>
                    Enter the public clinic number with + and country code. It
                    will appear on the home page and in receptionist answers.
                  </small>
                </>
              ) : (
                <textarea name="answer" required defaultValue={row?.answer} />
              )}
            </label>
          </>
        ) : (
          field("name", "Full name")
        )}
        {patients && (
          <>
            <div className="formRow">
              {field("phone", "Mobile number", "tel", true, {
                placeholder: "0300 1234567",
              })}
              {row?.dob
                ? field("dob", "Date of birth", "date", true, { max: today() })
                : field("reported_age", "Age in years", "number", true, {
                    min: 0,
                    max: 120,
                    step: 1,
                  })}
            </div>
            {field("email", "Email · optional", "email", false)}
            {field("gender", "Gender · optional", "text", false)}
            {field("address", "Address · optional", "text", false)}
          </>
        )}
        {docs && (
          <>
            <div className="formRow">
              <label>
                Specialty
                <select
                  name="specialty_id"
                  defaultValue={row?.specialty_id}
                  required
                >
                  {specs.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
              {field("qualifications", "Qualifications")}
            </div>
            <div className="formRow">
              {field("experience", "Experience (years)", "number", true, {
                min: 0,
                max: 80,
              })}
              {field("fee", "Fee (PKR)", "number", true, { min: 0 })}
              {field("duration", "Minutes per visit", "number", true, {
                min: 10,
                max: 120,
              })}
            </div>
            <h2>Weekly schedule</h2>
            <small>
              09:00 to 19:00 · Sunday closed. Leave both break times at 00:00
              for no break.
            </small>
            {week.map((day, i) => (
              <div key={i} className="schedule">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={!!hours[i]}
                    onChange={(e) => {
                      const n = { ...hours };
                      if (e.target.checked) n[i] = [540, 1080, 780, 840];
                      else delete n[i];
                      set(n);
                    }}
                  />
                  {day}
                </label>
                {hours[i]?.map((m, j) => (
                  <label key={j}>
                    {["Start", "End", "Break", "Return"][j]}
                    <input
                      type="time"
                      value={hm(m)}
                      required
                      onChange={(e) => {
                        const n = [...hours[i]];
                        n[j] = minute(e.target.value);
                        set({ ...hours, [i]: n });
                      }}
                    />
                  </label>
                ))}
              </div>
            ))}
            <label>
              Add leave day
              <input
                type="date"
                min={today()}
                onChange={(e) => {
                  if (e.target.value)
                    days([...new Set([...leave, e.target.value])]);
                  e.target.value = "";
                }}
              />
            </label>
            {leave.map((d) => (
              <button
                type="button"
                key={d}
                className="secondary"
                onClick={() => days(leave.filter((x) => x !== d))}
              >
                {d} <Trash2 />
              </button>
            ))}
          </>
        )}
        {docs && !row && (
          <>
            <h2>Doctor login · optional</h2>
            <small>
              Leave both blank to create the profile only. Fill both to also
              create this doctor's dashboard login.
            </small>
            <div className="formRow">
              {field("login_username", "Login username · optional", "text", false, {
                autoComplete: "off",
              })}
              {field("login_password", "Login password · optional", "password", false, {
                minLength: 12,
                autoComplete: "new-password",
              })}
            </div>
          </>
        )}
        {(docs || patients) && row && (
          <label>
            Status
            <select name="active" defaultValue={String(row.active)}>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </label>
        )}
        {["specialties", "services"].includes(table) &&
          field("description", "Description")}
        {table === "services" &&
          field("fee", "Price (PKR)", "number", true, { min: 0 })}
        {users && (
          <>
            {field("username", "Username")}
            {field("password", "Initial password", "password", true, {
              minLength: 12,
              autoComplete: "new-password",
            })}
            <label>
              Role
              <select
                name="role"
                value={role}
                onChange={(e) => assign(e.target.value)}
              >
                <option>Receptionist</option>
                <option>Administrator</option>
                <option>Doctor</option>
              </select>
            </label>
            {role === "Doctor" && (
              <label>
                Linked profile
                <select required name="doctor_id" defaultValue="">
                  <option value="" disabled>
                    Choose a doctor without a login
                  </option>
                  {unlinked.map((d) => (
                    <option value={d.id} key={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
                <small>
                  {unlinked.length
                    ? "Only doctors who do not have a login yet are shown. " +
                      "For a brand-new doctor, use Add doctor on the Doctors " +
                      "page and fill the optional login fields there."
                    : "Every active doctor already has a login. For a " +
                      "brand-new doctor, use Add doctor on the Doctors page " +
                      "and fill the optional login fields there."}
                </small>
              </label>
            )}
          </>
        )}
        <Submit busy={busy}>Save {names[table].toLowerCase()}</Submit>
      </form>
    </Modal>
  );
}
export function Knowledge() {
  const [table, pick] = useState("faqs");
  const query = useData("records/" + table);
  const { admin, open } = useApp();
  const edit = (row) => open({ type: "record", table, row });
  return (
    <Page
      title="Knowledge base"
      sub="Services, specialties, clinic hours and the contact number appear on the home page. Keep answers suitable for callers."
      actions={
        admin && (
          <button className="primary" onClick={() => edit()}>
            <Plus />
            Add {names[table].toLowerCase()}
          </button>
        )
      }
    >
      <div className="tabs">
        {["faqs", "services", "specialties"].map((t) => (
          <button
            className={table === t ? "selected" : ""}
            key={t}
            onClick={() => pick(t)}
          >
            {t === "faqs"
              ? "FAQs"
              : t === "services"
                ? "Services"
                : "Specialties"}
          </button>
        ))}
      </div>
      <Load query={query}>
        {(data) => (
          <Table
            key={table}
            data={data}
            columns={[
              ...(table === "faqs"
                ? [
                    [
                      "question",
                      "Question",
                      (x) => <div className="wrap">{x.question}</div>,
                    ],
                    [
                      "answer",
                      "Answer",
                      (x) => <div className="wrap">{x.answer}</div>,
                    ],
                  ]
                : [
                    ["name", "Name"],
                    [
                      "description",
                      "Description",
                      (x) => <div className="wrap">{x.description}</div>,
                    ],
                    ...(table === "services"
                      ? [["fee", "Price", (x) => money(x.fee)]]
                      : []),
                  ]),
              ...(admin
                ? [
                    [
                      "$edit",
                      "",
                      (x) => (
                        <button className="textBtn" onClick={() => edit(x)}>
                          Edit
                        </button>
                      ),
                    ],
                  ]
                : []),
            ]}
          />
        )}
      </Load>
    </Page>
  );
}
export function Staff() {
  const query = useData("users"),
    { open, user, save } = useApp();
  return (
    <Page
      title="Staff accounts"
      sub="Manage dashboard access by role."
      actions={
        <button
          className="primary"
          onClick={() => open({ type: "record", table: "users" })}
        >
          <Plus />
          Add account
        </button>
      }
    >
      <Load query={query}>
        {(rows) => (
          <Table
            data={rows}
            columns={[
              ["name", "Name"],
              ["username", "Username"],
              ["role", "Role"],
              [
                "active",
                "Status",
                (r) => <Badge>{r.active ? "Active" : "Inactive"}</Badge>,
              ],
              [
                "$action",
                "",
                (x) =>
                  x.id !== user.id && (
                    <button
                      className="textBtn"
                      onClick={() =>
                        open({
                          type: "confirm",
                          title: "Change account access?",
                          body: x.name + " will be signed out.",
                          action: () =>
                            save(
                              "users/" + x.id,
                              "PATCH",
                              null,
                              "Access updated",
                            ),
                        })
                      }
                    >
                      {x.active ? "Deactivate" : "Activate"}
                    </button>
                  ),
              ],
            ]}
          />
        )}
      </Load>
    </Page>
  );
}
export function Audit() {
  return (
    <Page
      title="Activity log"
      sub="Latest 500 administrative and access events."
    >
      <Load query={useData("audit")}>
        {(rows) => (
          <Table
            data={rows}
            columns={[
              [
                "created",
                "Recorded",
                (x) => dateText(x.created) + " · " + clock(x.created),
              ],
              ["actor", "Actor"],
              ["action", "Activity"],
            ]}
          />
        )}
      </Load>
    </Page>
  );
}
