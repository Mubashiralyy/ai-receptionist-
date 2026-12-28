import { useEffect, useRef, useState, createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  X,
  ChevronLeft,
  ChevronRight,
  Search,
  ArrowUpDown,
  Inbox,
  LoaderCircle,
} from "lucide-react";

export const AppContext = createContext();
export const useApp = () => useContext(AppContext);
export async function api(
  path,
  method = "GET",
  data,
  signal,
  keepalive = false,
) {
  const response = await fetch("/api/" + path, {
    method,
    signal,
    keepalive,
    headers: { "Content-Type": "application/json", "X-Clinic": "1" },
    body: JSON.stringify(data),
  });
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("Clinic API unavailable. Check the local server.");
  }
  if (!response.ok) {
    if (response.status === 401 && path !== "login" && path !== "me")
      window.dispatchEvent(new Event("expired"));
    throw Object.assign(
      new Error(result.detail || "Unable to complete request."),
      { status: response.status },
    );
  }
  return result;
}
export function useData(path, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api(path),
    enabled,
    refetchInterval: (query) =>
      query.state.status === "error" ? false : 30000,
    staleTime: 8000,
    retry: false,
  });
}
const pakistanDay = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Karachi",
});
export const dayOf = (t) => pakistanDay.format(new Date(t));
export const dateText = (
  t,
  opts = { day: "numeric", month: "short", year: "numeric" },
) =>
  new Date(t).toLocaleDateString("en-GB", {
    ...opts,
    timeZone: "Asia/Karachi",
  });
export const clock = (t) =>
  new Date(t).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Karachi",
  });
export const today = () => dayOf(Date.now());
export const shift = (d, n) =>
  new Date(Date.parse(d) + n * 86400000).toISOString().slice(0, 10);
export const money = (n) => "PKR " + Number(n).toLocaleString("en-US");
export const percent = (n) => (100 * n).toFixed(1) + "%";
export const label = (x) => x.replaceAll("_", " ");
export const initials = (n) =>
  n
    .split(" ")
    .map((x) => x[0])
    .slice(0, 2)
    .join("");
export function Person({ name, sub }) {
  return (
    <div className="person">
      <span className={"avatar a" + (name.charCodeAt(0) % 5)}>
        {initials(name)}
      </span>
      <div>
        <strong>{name}</strong>
        {sub && <small>{sub}</small>}
      </div>
    </div>
  );
}
export function Badge({ children }) {
  return (
    <span className={"badge " + String(children).replaceAll(" ", "")}>
      {children}
    </span>
  );
}
export function Empty({ text = "No matching records" }) {
  return (
    <div className="empty">
      <Inbox />
      {text}
    </div>
  );
}
export function Modal({ title, children, close, wide = false }) {
  const ref = useRef(),
    { toast } = useApp();
  useEffect(() => {
    const d = ref.current;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      aria-label={title}
      ref={ref}
      onCancel={close}
      className={wide ? "wide" : ""}
    >
      <div className="modalHead">
        <h2>{title}</h2>
        <button className="icon" aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      <div className="modalBody">
        {children}
        {toast?.error && (
          <div className="notice" role="alert">
            {toast.message}
          </div>
        )}
      </div>
    </dialog>
  );
}
export function Page({ title, sub, actions, children }) {
  return (
    <>
      <div className="pageHead">
        <div>
          <h1>{title}</h1>
          <p>{sub}</p>
        </div>
        <div className="actions">{actions}</div>
      </div>
      {children}
    </>
  );
}
export function Submit({ busy, children }) {
  return (
    <button className="primary" disabled={busy}>
      {busy && <LoaderCircle className="animate-spin" />}
      {children}
    </button>
  );
}
export function SearchBox({ value, set, placeholder = "Search records" }) {
  return (
    <div className="search">
      <Search />
      <input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={value}
        onChange={(e) => set(e.target.value)}
      />
    </div>
  );
}
export function Table({
  data,
  columns,
  filters,
  placeholder,
  initial = "",
  pageSize = 9,
  empty,
}) {
  const [q, set] = useState(initial),
    [page, go] = useState(0),
    [sort, by] = useState([]);
  const filtered = data.filter((r) =>
    Object.values(r).some(
      (v) =>
        typeof v !== "object" &&
        String(v).toLowerCase().includes(q.toLowerCase()),
    ),
  );
  const [key, dir] = sort;
  if (key)
    filtered.sort(
      (a, b) =>
        String(a[key] ?? "").localeCompare(String(b[key] ?? ""), "en", {
          numeric: true,
        }) * dir,
    );
  const last = Math.max(0, Math.ceil(filtered.length / pageSize) - 1),
    p = Math.min(last, page);
  return (
    <div className="panel tableBox">
      <div className="tools">
        <SearchBox
          value={q}
          set={(v) => {
            set(v);
            go(0);
          }}
          placeholder={placeholder}
        />
        {filters}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {columns.map(([k, t]) => (
                <th key={k}>
                  {k.startsWith("$") ? (
                    t
                  ) : (
                    <button onClick={() => by([k, k === key ? -dir : 1])}>
                      {t}
                      <ArrowUpDown size={13} />
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.slice(p * pageSize, (p + 1) * pageSize).map((r) => (
              <tr key={r.id}>
                {columns.map(([k, , render]) => (
                  <td key={k}>{render ? render(r) : r[k]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!filtered.length && <Empty text={empty} />}
      <div className="pager">
        <span>
          {filtered.length ? p * pageSize + 1 : 0}–
          {Math.min(filtered.length, (p + 1) * pageSize)} of {filtered.length}
        </span>
        <button
          aria-label="Previous page"
          disabled={!p}
          onClick={() => go(p - 1)}
        >
          <ChevronLeft />
        </button>{" "}
        {p + 1} / {last + 1}{" "}
        <button
          aria-label="Next page"
          disabled={p >= last}
          onClick={() => go(p + 1)}
        >
          <ChevronRight />
        </button>
      </div>
    </div>
  );
}
export function Load({ query, children }) {
  if (query.isError)
    return (
      <div className="notice">
        {query.error.message}{" "}
        <button onClick={() => query.refetch()}>Retry</button>
      </div>
    );
  return query.data === undefined ? (
    <div aria-label="Loading" className="skeleton" />
  ) : (
    children(query.data)
  );
}
