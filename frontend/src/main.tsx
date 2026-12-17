import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowLeftRight,
  Bell,
  ChevronRight,
  CircleCheck,
  FlaskConical,
  FolderSearch,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import "@fontsource-variable/inter/index.css";
import "./styles.css";
import {
  api,
  type Account,
  type Config,
  type Data,
  type Payment,
  type Security,
  type User,
  errorText,
  Failure,
  go,
  words,
} from "./api";
import { Session } from "./Session";
import { Accounts, History, Ledger, Operation, Overview, type Action } from "./Finance";
import { Operations, Alerts, CaseView, Events, Reports } from "./Security";
import { Loading, Logo, Problem, Modal } from "./ui";

const workspace = [
  ["overview", "Overview", LayoutDashboard],
  ["accounts", "Accounts", Landmark],
  ["transactions", "Transactions", ArrowLeftRight],
] as const;
const monitoring = [
  ["security", "Operations", ShieldCheck],
  ["alerts", "Alerts", ShieldAlert],
  ["investigations", "Investigations", FolderSearch],
  ["events", "Event timeline", Activity],
] as const;

function Dashboard({
  user,
  config,
  exit,
}: {
  user: User;
  config: Config;
  exit: (reason: string) => void;
}) {
  const [route, setRoute] = useState(location.hash.slice(1)),
    [menu, toggle] = useState(false);
  const [data, set] = useState<Data | null>(null),
    [error, fail] = useState(""),
    [toast, notify] = useState("");
  const [updated, time] = useState(""),
    [busy, setBusy] = useState(false),
    [revision, bump] = useState(0);
  const [action, open] = useState<Action | null>(null),
    [ledger, show] = useState<{ id: string; alertId?: string } | null>(null);
  const [confirmReset, confirm] = useState(false),
    [resetting, setResetting] = useState(false),
    [resetError, showResetError] = useState("");
  const allowed = user.role !== "customer";
  const [page, id] = route.split("?")[0].split("/");
  const section =
    [...workspace, ...(allowed ? monitoring : [])].find((item) => item[0] === page) ?? workspace[0];
  const group = monitoring.some((item) => item[0] === section[0]) ? "Security" : "Workspace";
  const openAlerts = data?.security?.alerts.filter((a) => a.status === "open").length ?? 0;
  const name =
    user.username
      .split(/[._-]+/)
      .filter(Boolean)
      .map(words)
      .join(" ") || user.username;
  async function refresh() {
    setBusy(true);
    try {
      const [accounts, transactions, security] = await Promise.all([
        api<Account[]>("/accounts"),
        api<Payment[]>("/transactions"),
        allowed ? api<Security>("/security/overview") : null,
      ]);
      const next = { accounts, transactions, security };
      set(next);
      fail("");
      time(new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }));
      return next;
    } finally {
      setBusy(false);
    }
  }
  function reload() {
    refresh()
      .then(() => bump((v) => v + 1))
      .catch((e) => fail(errorText(e)));
  }
  useEffect(() => {
    function navigate() {
      toggle(false);
      open(null);
      show(null);
      setRoute(location.hash.slice(1));
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", navigate);
    reload();
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  useEffect(() => {
    if (toast) {
      const timer = setTimeout(() => notify(""), 3400);
      return () => clearTimeout(timer);
    }
  }, [toast]);
  async function done(tx?: string) {
    open(null);
    try {
      const fresh = await refresh();
      const alert = fresh.security?.alerts.find((a) => a.transaction_id === tx);
      notify(tx ? "Transaction posted" : "Account created");
      if (tx && alert) go("alerts/" + alert.id);
    } catch {
      fail("Saved successfully. Refresh to see the latest activity.");
    }
  }
  async function signOut() {
    try {
      await api("/auth/logout", {});
      exit("");
    } catch (e) {
      if (e instanceof Failure && e.status === 401) exit("");
      else fail(errorText(e));
    }
  }
  async function resetDemo() {
    if (resetting) return;
    setResetting(true);
    showResetError("");
    try {
      await api<User>("/auth/demo", {});
      history.replaceState(null, "", "#overview");
      location.reload();
    } catch (e) {
      showResetError(errorText(e));
      setResetting(false);
    }
  }
  const inspect = (id: string, alertId?: string) => show({ id, alertId });
  function content(data: Data) {
    const props = { data, config, open, inspect },
      security = data.security;
    if (page === "accounts") return <Accounts {...props} />;
    if (page === "transactions") return <History {...props} />;
    if (security) {
      if (page === "security") return <Operations security={security} user={user} />;
      if (page === "alerts")
        return id && /^alt_[a-f0-9]{32}$/.test(id) ? (
          <CaseView id={id} config={config} inspect={inspect} refresh={refresh} />
        ) : (
          <Alerts security={security} />
        );
      if (page === "events") return <Events security={security} />;
      if (page === "investigations") return <Reports security={security} />;
    }
    return <Overview {...props} />;
  }
  function links(items: typeof workspace | typeof monitoring) {
    return items.map(([key, label, Icon]) => (
      <a
        key={key}
        href={"#" + key}
        aria-current={section[0] === key ? "page" : undefined}
        onClick={() => toggle(false)}
      >
        <Icon size={19} />
        {label}
        {key === "alerts" && openAlerts > 0 && <span className="count">{openAlerts}</span>}
      </a>
    ));
  }
  return (
    <div
      className={"shell" + (menu ? " showMenu" : "")}
      onKeyDown={(e) => {
        if (e.key === "Escape") toggle(false);
      }}
    >
      {menu && <button aria-label="Dismiss menu" className="scrim" onClick={() => toggle(false)} />}
      <aside className="sidebar">
        <div className="sideTop">
          <Logo />
          <button aria-label="Close menu" className="icon mobile" onClick={() => toggle(false)}>
            <X size={18} />
          </button>
        </div>
        <nav aria-label="Main">
          <h2>Workspace</h2>
          {links(workspace)}
          {allowed && (
            <>
              <h2>Security</h2>
              {links(monitoring)}
            </>
          )}
        </nav>
        <div className="sideBottom">
          <div className="environment">
            <FlaskConical size={16} />
            {config.hosted ? "Private demo" : "Simulation only"}
          </div>
          <div className="profile">
            <span className="avatar">
              {name
                .split(" ")
                .slice(0, 2)
                .map((w) => w[0])
                .join("")
                .toUpperCase()}
            </span>
            <div>
              <strong title={user.username}>{name}</strong>
              <small>{words(user.role)}</small>
            </div>
            <button className="icon" aria-label="Sign out" title="Sign out" onClick={signOut}>
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>
      <div className="body">
        <header>
          <button className="icon mobile" aria-label="Open menu" onClick={() => toggle(true)}>
            <Menu size={21} />
          </button>
          <span className="group">
            {group}
            <ChevronRight size={14} />
          </span>
          <strong>{section[1]}</strong>
          <div className="tools">
            {config.hosted && (
              <button
                className="link resetDemo"
                onClick={() => {
                  showResetError("");
                  confirm(true);
                }}
              >
                <RotateCcw size={15} />
                Reset demo
              </button>
            )}
            {updated && <span>Updated {updated}</span>}
            <button
              className="icon"
              aria-label="Refresh"
              title="Refresh data"
              disabled={busy}
              onClick={reload}
            >
              <RefreshCw className={busy ? "spin" : ""} size={16} />
            </button>
            {allowed && (
              <a className="icon bell" href="#alerts?status=open" aria-label="Open alerts">
                <Bell size={19} />
                {openAlerts > 0 && <i />}
              </a>
            )}
          </div>
        </header>
        <main className="content" key={route + ":" + revision}>
          <Problem text={error} />
          {data ? content(data) : !error && <Loading />}
        </main>
      </div>
      {action && data && (
        <Operation action={action} config={config} data={data} close={() => open(null)} done={done} />
      )}
      {ledger && data && <Ledger {...ledger} accounts={data.accounts} close={() => show(null)} />}
      {confirmReset && (
        <Modal
          title="Reset your demo?"
          onClose={() => {
            if (!resetting) confirm(false);
          }}
        >
          <p>
            This clears your simulated transfers, alerts and reports in this browser. You’ll start with
            three fresh accounts.
          </p>
          <Problem text={resetError} />
          <div className="actions resetActions">
            <button className="secondary" disabled={resetting} onClick={() => confirm(false)}>
              Cancel
            </button>
            <button className="primary" disabled={resetting} onClick={resetDemo}>
              {resetting ? "Resetting…" : "Start fresh"}
            </button>
          </div>
        </Modal>
      )}
      {toast && (
        <div role="status" className="toast">
          <CircleCheck size={18} />
          {toast}
        </div>
      )}
    </div>
  );
}

function App() {
  const [config, configure] = useState<Config | null>(null),
    [user, enter] = useState<User | null>(null),
    [error, fail] = useState("");
  useEffect(() => {
    async function boot() {
      const cfg = await api<Config>("/config");
      if (!cfg.hosted || cfg.returning) {
        try {
          enter(await api<User>("/auth/me"));
        } catch (e) {
          if (!(e instanceof Failure && e.status === 401)) throw e;
        }
      }
      configure(cfg);
    }
    const expired = () => exit("Your session ended. Open a new session to continue.");
    window.addEventListener("expired", expired);
    boot().catch((e) => fail(errorText(e)));
    return () => window.removeEventListener("expired", expired);
  }, []);
  function exit(message: string) {
    enter(null);
    fail(message);
    go("overview");
  }
  if (!config)
    return error ? (
      <div className="loading">
        <Problem text={error} />
        <button className="secondary" onClick={() => location.reload()}>
          Retry
        </button>
      </div>
    ) : (
      <Loading />
    );
  return user ? (
    <Dashboard config={config} user={user} exit={exit} />
  ) : (
    <Session config={config} enter={enter} message={error} />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
