import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Routes,
  Route,
  NavLink,
  Navigate,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  QueryClient,
  QueryClientProvider,
  useQueryClient,
} from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import {
  LayoutDashboard,
  CalendarDays,
  Users,
  Stethoscope,
  PhoneCall,
  AudioLines,
  BookOpen,
  FlaskConical,
  UsersRound,
  ScrollText,
  PanelLeft,
  Search,
  ChevronRight,
  LogOut,
  KeyRound,
  Menu,
  LockKeyhole,
  UserRound,
  CheckCircle2,
  AlertCircle,
  ShieldCheck,
  House,
  ArrowLeft,
  X,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import Landing from "./Landing";
import {
  AppContext,
  api,
  useData,
  Modal,
  Submit,
  initials,
  SearchBox,
  Load,
  Person,
} from "./ui";
const Dashboard = React.lazy(() => import("./Dashboard"));
import { Appointments, VisitModal } from "./Appointments";
import { Directory, RecordModal, Knowledge, Staff, Audit } from "./Records";
import { Calls, Console, Lab } from "./Intelligence";

const client = new QueryClient();
const routes = [
  ["dashboard", "Overview", LayoutDashboard, Dashboard, "Workspace"],
  ["appointments", "Appointments", CalendarDays, Appointments],
  ["patients", "Patients", Users, Directory],
  ["doctors", "Doctors", Stethoscope, Directory],
  ["console", "Voice console", AudioLines, Console, "AI receptionist"],
  ["calls", "Call history", PhoneCall, Calls],
  ["knowledge", "Knowledge base", BookOpen, Knowledge],
  ["lab", "ML laboratory", FlaskConical, Lab],
  ["staff", "Staff accounts", UsersRound, Staff, "Administration"],
  ["activity", "Activity log", ScrollText, Audit],
];
function Brand() {
  return (
    <div className="brand">
      <img src="/mark.svg" alt="" />
      <div>
        MediCare<small>Multispecialty Clinic</small>
      </div>
    </div>
  );
}
function Login({ done }) {
  const {
    register,
    handleSubmit,
    formState: { isSubmitting },
  } = useForm();
  const [error, set] = useState("");
  async function login(data) {
    try {
      done(await api("login", "POST", data));
    } catch (e) {
      set(e.message);
    }
  }
  return (
    <div className="login">
      <section>
        <Brand />
        <div className="loginArt">
          <svg viewBox="0 0 620 220" aria-hidden="true">
            <g stroke="#2dd4bf" fill="none">
              {[32, 54, 76, 98].map((r) => (
                <circle key={r} cx="310" cy="110" r={r} opacity=".2" />
              ))}
              <path
                strokeWidth="4"
                strokeLinejoin="round"
                d="M0 110H170L186 91L200 125L214 110H264L287 58L312 171L338 86L358 110H418L433 98L446 119L460 110H620"
              />
            </g>
            <circle cx="312" cy="171" r="6" fill="#5eead4" />
          </svg>
          <h1>One place for your clinic.</h1>
          <p>
            Manage appointments, follow up on calls and review the AI
            receptionist’s work.
          </p>
        </div>
        <div className="mini">
          <ShieldCheck /> Staff access only
        </div>
      </section>
      <form onSubmit={handleSubmit(login)}>
        <Brand />
        <h1>Welcome back</h1>
        <p>Sign in to your clinic workspace.</p>
        <label>
          <span>
            <UserRound />
            Username
          </span>
          <input required autoComplete="username" {...register("username")} />
        </label>
        <label>
          <span>
            <LockKeyhole />
            Password
          </span>
          <input
            required
            type="password"
            autoComplete="current-password"
            {...register("password")}
          />
        </label>
        {error && (
          <p role="alert" className="danger">
            {error}
          </p>
        )}
        <Submit busy={isSubmitting}>
          Sign in <ChevronRight />
        </Submit>
        <a className="clinicHome" href="/">
          <ArrowLeft /> Back to clinic home
        </a>
      </form>
    </div>
  );
}
function Workspace({ user }) {
  const qc = useQueryClient(),
    location = useLocation(),
    nav = useNavigate();
  const admin = user.role === "Administrator",
    doctor = user.role === "Doctor";
  const [compact, collapse] = useState(false),
    [mobile, show] = useState(false),
    [modal, open] = useState(null),
    [toast, notify] = useState(null),
    [q, set] = useState(""),
    [busy, wait] = useState(false);
  const visits = useData("appointments"),
    patients = useData("records/patients"),
    doctors = useData("records/doctors"),
    specs = useData("records/specialties");
  const paths = routes.filter((r, i) => i < 4 || (!doctor && (i < 8 || admin)));
  const active = paths.find((r) => "/" + r[0] === location.pathname);
  const close = () => open(null);
  useEffect(() => {
    show(false);
    close();
  }, [location.pathname]);
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => notify(null), 4500);
      return () => clearTimeout(t);
    }
  }, [toast]);
  useEffect(() => {
    const handler = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        open({ type: "search" });
      }
      if (e.key === "Escape") show(false);
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);
  async function save(path, method, data, message, after) {
    if (busy) return;
    wait(true);
    try {
      const r = await api(path, method, data);
      if (!["password", "logout"].includes(path)) await qc.invalidateQueries();
      close();
      notify({ message });
      after?.(r);
    } catch (e) {
      notify({ message: e.message, error: true });
    } finally {
      wait(false);
    }
  }
  const signout = () => {
    // Full navigation discards in-memory queries after unmount.
    window.location.replace("/login");
  };
  const failed = [visits, patients, doctors, specs].find(
    (x) => x.isError || !x.data,
  );
  const ctx = {
    user,
    doctor,
    admin,
    toast,
    visits: visits.data,
    patients: patients.data,
    doctors: doctors.data,
    specs: specs.data,
    save,
    open,
    close,
    busy,
    notify,
  };
  const matches = [
    ...(patients.data || []).map((x) => ({ ...x, page: "patients" })),
    ...(doctors.data || []).map((x) => ({ ...x, page: "doctors" })),
  ]
    .filter((x) =>
      (x.name + " " + (x.phone || "")).toLowerCase().includes(q.toLowerCase()),
    )
    .slice(0, 7);
  const toastBox = toast && (
    <div className={"toast " + (toast.error ? "error" : "")} role="status">
      {toast.error ? <AlertCircle /> : <CheckCircle2 />}
      {toast.message}
      <button aria-label="Dismiss" onClick={() => notify(null)}>
        <X />
      </button>
    </div>
  );
  return (
    <AppContext.Provider value={ctx}>
      <div
        className={
          "shell " + (compact ? "compact " : "") + (mobile ? "mobile" : "")
        }
      >
        {mobile && (
          <button
            className="shade"
            aria-label="Close menu"
            onClick={() => show(false)}
          />
        )}
        <aside>
          <Brand />
          <nav>
            {paths.map(([path, name, Icon, , group]) => (
              <React.Fragment key={path}>
                {group && <h3>{group}</h3>}
                <NavLink to={"/" + path} end title={name}>
                  <Icon />
                  <span>{name}</span>
                </NavLink>
              </React.Fragment>
            ))}
          </nav>
          <button
            className="account"
            title="My account"
            onClick={() => open({ type: "account" })}
          >
            <span className="avatar">{initials(user.name)}</span>
            <span>
              {user.name}
              <small>{user.role}</small>
            </span>
            <ChevronRight />
          </button>
        </aside>
        <section className="content">
          <header>
            <button
              className="icon desktop"
              aria-label="Collapse navigation"
              onClick={() => collapse(!compact)}
            >
              <PanelLeft />
            </button>
            <button
              className="icon hamburger"
              aria-label="Open menu"
              onClick={() => show(true)}
            >
              <Menu />
            </button>
            <span className="crumb">
              Clinic workspace <ChevronRight />
            </span>
            <strong>{active?.[1]}</strong>
            <div className="grow" />
            <button
              className="quick"
              aria-label="Search"
              onClick={() => open({ type: "search" })}
            >
              <Search />
              <span>Search clinic</span>
              <kbd>Ctrl K</kbd>
            </button>
            <a
              className="clinicHome"
              href="/"
              title="Clinic home"
              aria-label="Clinic home"
            >
              <House /> <span>Clinic home</span>
            </a>
            <button
              aria-label="Account"
              className="avatar"
              onClick={() => open({ type: "account" })}
            >
              {initials(user.name)}
            </button>
          </header>
          <main>
            {failed ? (
              <Load query={failed}>{() => null}</Load>
            ) : (
              <React.Suspense fallback={<div className="skeleton" />}>
                <Routes>
                  {paths.map(([path, , , View]) => (
                    <Route
                      key={path}
                      path={"/" + path}
                      element={<View key={path} table={path} />}
                    />
                  ))}
                  <Route
                    path="*"
                    element={<Navigate to="/dashboard" replace />}
                  />
                </Routes>
              </React.Suspense>
            )}
          </main>
        </section>
        {modal?.type === "account" && (
          <Modal title="My account" close={close}>
            <Person name={user.name} sub={user.role} />
            <form
              onSubmit={(e) => {
                e.preventDefault();
                save(
                  "password",
                  "POST",
                  Object.fromEntries(new FormData(e.target)),
                  "Password changed",
                  signout,
                );
              }}
            >
              <label>
                Current password
                <input
                  type="password"
                  required
                  name="current"
                  autoComplete="current-password"
                />
              </label>
              <label>
                New password · 12 characters minimum
                <input
                  required
                  minLength="12"
                  type="password"
                  name="password"
                  autoComplete="new-password"
                />
              </label>
              <Submit busy={busy}>
                <KeyRound />
                Change password
              </Submit>
            </form>
            <button
              className="secondary mt-3"
              onClick={() =>
                save("logout", "POST", null, "Signed out", signout)
              }
            >
              <LogOut />
              Sign out
            </button>
          </Modal>
        )}
        {modal?.type === "search" && (
          <Modal title="Search patients and doctors" close={close}>
            <SearchBox value={q} set={set} placeholder="Name or phone number" />
            {matches.map((x) => (
              <button
                key={x.page + x.id}
                className="match"
                onClick={() => {
                  close();
                  nav("/" + x.page + "?id=" + x.id);
                }}
              >
                <Person
                  name={x.name}
                  sub={x.page === "doctors" ? "Doctor" : "Patient"}
                />
                <ChevronRight />
              </button>
            ))}
            {!matches.length && <p>No results</p>}
          </Modal>
        )}
        {modal?.type === "confirm" && (
          <Modal title={modal.title} close={close}>
            <p>{modal.body}</p>
            <div className="actions mt-5">
              <button className="secondary" onClick={close}>
                Go back
              </button>
              <button
                disabled={busy}
                className="primary"
                onClick={modal.action}
              >
                Confirm
              </button>
            </div>
          </Modal>
        )}
        {modal?.type === "visit" && <VisitModal {...modal} />}
        {modal?.type === "record" && <RecordModal {...modal} />}
        {toastBox}
      </div>
    </AppContext.Provider>
  );
}
function App() {
  const { pathname } = useLocation();
  return pathname === "/" ? <Landing brand={<Brand />} /> : <StaffApp />;
}
function StaffApp() {
  const { pathname } = useLocation();
  const qc = useQueryClient(),
    session = useData("me");
  useEffect(() => {
    const f = () => {
      // Full navigation discards in-memory queries after unmount.
      window.location.replace("/login");
    };
    window.addEventListener("expired", f);
    return () => window.removeEventListener("expired", f);
  }, []);
  if (session.isPending) return <div className="skeleton" />;
  if (session.data && !session.isError && pathname === "/login")
    return <Navigate to="/dashboard" replace />;
  return session.data && !session.isError ? (
    <Workspace user={session.data} />
  ) : (
    <Login done={(u) => qc.setQueryData(["me"], u)} />
  );
}
createRoot(document.getElementById("root")).render(
  <BrowserRouter>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </BrowserRouter>,
);
