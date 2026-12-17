import { useEffect, useState } from "react";
import {
  Activity,
  CircleCheckBig,
  Files,
  Fingerprint,
  FolderSearch,
  Search,
  ShieldAlert,
  Sparkles,
  ChevronRight,
  ListChecks,
} from "lucide-react";
import {
  api,
  type Alert,
  type Case,
  type Audit,
  type Config,
  type Security,
  type Investigation,
  type User,
  type Data,
  date,
  errorText,
  go,
  levels,
  money,
  ruleNames,
  short,
  titleOf,
  words,
} from "./api";
import { Empty, Identifier, Loading, Metric, PageHeading, Panel, Pill, Problem } from "./ui";

export function Timeline({ events }: { events: Audit[] }) {
  return events.length ? (
    <ol className="timeline">
      {events.map((e) => (
        <li key={e.id}>
          <span className={"token " + e.outcome}>
            <Activity size={16} />
          </span>
          <div>
            <details>
              <summary>
                {words(e.kind)}
                {e.amount_cents !== null ? " · " + money(e.amount_cents) : ""}
              </summary>
              <div className="eventDetails">
                <span>
                  Event <Identifier value={e.id} />
                </span>
                {e.actor_id && (
                  <span>
                    Actor <Identifier value={e.actor_id} />
                  </span>
                )}
                {e.resource_id && (
                  <span>
                    Resource <Identifier value={e.resource_id} />
                  </span>
                )}
                {e.transaction_id && (
                  <span>
                    Posting <Identifier value={e.transaction_id} />
                  </span>
                )}
                <span>
                  Request <Identifier value={e.correlation_id} />
                </span>
              </div>
            </details>
            <time>
              {date(e.created_at)} · {words(e.outcome)}
            </time>
          </div>
        </li>
      ))}
    </ol>
  ) : (
    <Empty>No recorded events.</Empty>
  );
}

export function Operations({ security, user }: { security: Security; user: User }) {
  const [audit, result] = useState(""),
    [busy, set] = useState(false);
  const { alerts, events } = security;
  const active = alerts.filter((a) => a.status === "investigating");
  async function reconcile() {
    set(true);
    try {
      const r = await api<{ accounts_checked: number; mismatches: string[] }>("/security/reconcile", {});
      result(r.accounts_checked + " accounts checked · " + r.mismatches.length + " mismatches");
    } catch (e) {
      result(errorText(e));
    } finally {
      set(false);
    }
  }
  return (
    <>
      <PageHeading
        title="Security operations"
        text="Monitor rule matches and review the event timeline."
      >
        {user.role === "admin" && (
          <button disabled={busy} onClick={reconcile} className="secondary">
            <ListChecks size={18} />
            Reconcile ledger
          </button>
        )}
        <button onClick={() => go("alerts")} className="primary">
          <ShieldAlert size={18} />
          Review alerts
        </button>
      </PageHeading>
      {audit && <p className="notice">{audit}</p>}
      <div className="metrics">
        <Metric label="Total alerts" icon={<ShieldAlert size={18} />} value={alerts.length}>
          {alerts.filter((a) => a.status === "open").length} open
        </Metric>
        <Metric label="Under investigation" icon={<FolderSearch size={18} />} value={active.length}>
          <button className="link" onClick={() => go("alerts?status=investigating")}>
            View active cases
          </button>
        </Metric>
        <Metric
          label="Resolved"
          icon={<CircleCheckBig size={18} />}
          value={alerts.filter((a) => a.status === "resolved").length}
        >
          All recorded alerts
        </Metric>
      </div>
      <div className="securityGrid">
        <div className="stack">
          <Panel title="Alerts by severity">
            <div className="breakdown">
              {levels.map((level) => {
                const count = alerts.filter((a) => a.severity === level).length;
                return (
                  <button
                    key={level}
                    className={"bar " + level}
                    onClick={() => go("alerts?severity=" + level)}
                  >
                    <span>{words(level)}</span>
                    <i>
                      <b style={{ width: (100 * count) / Math.max(1, alerts.length) + "%" }} />
                    </i>
                    <strong>{count}</strong>
                  </button>
                );
              })}
            </div>
          </Panel>
          <Panel
            title="Flagged transactions"
            action={
              <button className="link" onClick={() => go("alerts")}>
                All alerts
              </button>
            }
          >
            <AlertRows rows={alerts.filter((a) => a.transaction_id).slice(0, 6)} compact />
          </Panel>
        </div>
        <Panel
          title="Security events"
          action={
            <button className="link" onClick={() => go("events")}>
              Full timeline
            </button>
          }
        >
          <Timeline events={events.slice(0, 8)} />
        </Panel>
      </div>
    </>
  );
}

function AlertRows({ rows, compact = false }: { rows: Alert[]; compact?: boolean }) {
  if (!rows.length) return <Empty>No alerts match this view.</Empty>;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Alert</th>
            <th>Severity</th>
            <th className="right">Risk</th>
            {!compact && (
              <>
                <th>Created</th>
                <th>Status</th>
              </>
            )}
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id} onClick={() => go("alerts/" + a.id)}>
              <td>
                <button className="tableLink column">
                  {titleOf(a)}
                  <small>{short(a.id)}</small>
                </button>
              </td>
              <td>
                <Pill value={a.severity} />
              </td>
              <td className="right">
                <b>{a.score}</b>
                <small>/100</small>
              </td>
              {!compact && (
                <>
                  <td>{date(a.created_at)}</td>
                  <td>
                    <Pill value={a.status} />
                  </td>
                </>
              )}
              <td>
                <ChevronRight size={16} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Alerts({ security }: { security: Security }) {
  const params = new URLSearchParams(location.hash.split("?")[1]);
  const [q, search] = useState(""),
    [severity, level] = useState(params.get("severity") || ""),
    [status, state] = useState(params.get("status") || "");
  const rows = security.alerts.filter(
    (a) =>
      (!severity || a.severity === severity) &&
      (!status || a.status === status) &&
      [a.id, a.transaction_id, a.account_id, a.event_id, ...a.rules.map((r) => ruleNames[r])]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  return (
    <>
      <PageHeading title="Alerts" text="Inspect the rules, evidence and status for each alert." />
      <div className="filters">
        <label className="search">
          <Search size={17} />
          <input
            type="search"
            aria-label="Search alerts"
            placeholder="Search alerts, rules or IDs"
            value={q}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        <select aria-label="Severity" value={severity} onChange={(e) => level(e.target.value)}>
          <option value="">All severities</option>
          {levels.map((l) => (
            <option key={l} value={l}>
              {words(l)}
            </option>
          ))}
        </select>
        <select aria-label="Status" value={status} onChange={(e) => state(e.target.value)}>
          <option value="">All statuses</option>
          {["open", "investigating", "resolved"].map((l) => (
            <option key={l} value={l}>
              {words(l)}
            </option>
          ))}
        </select>
      </div>
      <section className="panel">
        <AlertRows rows={rows} />
      </section>
    </>
  );
}

export function Reports({ security }: { security: Security }) {
  const active = security.alerts.filter((a) => a.status === "investigating");
  return (
    <>
      <PageHeading title="Investigations" text="Active cases and saved advisory reports." />
      <div className="stack">
        <Panel
          title="Under investigation"
          action={
            <button className="link" onClick={() => go("alerts")}>
              Review alerts
            </button>
          }
        >
          <AlertRows rows={active} />
        </Panel>
        <Panel title="Recent reports">
          {security.reports.length ? (
            security.reports.map((i) => (
              <button
                className="reportRow"
                key={i.id}
                onClick={() => go("alerts/" + i.alert_id + "?report=" + i.id)}
              >
                <span className="token">
                  <Files size={18} />
                </span>
                <span>
                  <b>{i.report.summary}</b>
                  <small>
                    {date(i.created_at)} · {i.provider === "demo" ? "Demo provider" : "Live model"} ·{" "}
                    {short(i.id)}
                  </small>
                </span>
                <ChevronRight size={17} />
              </button>
            ))
          ) : (
            <Empty>Generate a report from an alert to see it here.</Empty>
          )}
        </Panel>
      </div>
    </>
  );
}

export function Events({ security }: { security: Security }) {
  const [q, search] = useState("");
  return (
    <>
      <PageHeading
        title="Event timeline"
        text="The 100 most recent events. Expand a row for its audit identifiers."
      />
      <div className="filters">
        <label className="search">
          <Search size={17} />
          <input
            type="search"
            aria-label="Search events"
            placeholder="Search event type, outcome or ID"
            value={q}
            onChange={(e) => search(e.target.value)}
          />
        </label>
      </div>
      <section className="panel">
        <Timeline
          events={security.events.filter((e) =>
            [
              words(e.kind),
              e.id,
              e.transaction_id,
              e.actor_id,
              e.correlation_id,
              e.resource_id,
              e.outcome,
            ]
              .join(" ")
              .toLowerCase()
              .includes(q.toLowerCase()),
          )}
        />
      </section>
    </>
  );
}

function Output({ item }: { item: Investigation }) {
  const r = item.report;
  return (
    <article className="report">
      <div className="reportMeta">
        {item.provider === "demo" ? "Demo provider · No live model" : "Live model · " + item.model} ·{" "}
        {date(item.created_at)}
      </div>
      <h3>Summary</h3>
      <p>{r.summary}</p>
      <h3>Potential concern</h3>
      <p>{r.concern}</p>
      <h3>Supporting evidence</h3>
      {r.findings.map((f, n) => (
        <div key={n}>
          <p>{f.observation}</p>
          <div className="refs">
            {f.references.map((id, i) => (
              <Identifier key={i} value={id} />
            ))}
          </div>
        </div>
      ))}
      <h3>Risk assessment</h3>
      <p>{r.risk_assessment}</p>
      <h3>Alternative explanations</h3>
      {r.alternatives.map((a, n) => (
        <p key={n}>{a}</p>
      ))}
      <h3>Recommended checks</h3>
      <ol>
        {r.next_steps.map((a, n) => (
          <li key={n}>{a}</li>
        ))}
      </ol>
      <h3>Limitations</h3>
      <p>{r.limitations}</p>
    </article>
  );
}

export function CaseView({
  id,
  config,
  inspect,
  refresh,
}: {
  id: string;
  config: Config;
  inspect: (tx: string, alert: string) => void;
  refresh: () => Promise<Data>;
}) {
  const [entry, put] = useState<Case | null>(null),
    [error, fail] = useState(""),
    [busy, lock] = useState(""),
    [selected, choose] = useState(new URLSearchParams(location.hash.split("?")[1]).get("report") || "");
  const path = "/security/alerts/" + id;
  useEffect(() => {
    let active = true;
    api<Case>(path)
      .then((r) => {
        if (active) put(r);
      })
      .catch((e) => fail(errorText(e)));
    return () => {
      active = false;
    };
  }, [path]);
  async function update(status?: string) {
    if (busy) return;
    fail("");
    lock(status ? "status" : "ai");
    try {
      if (status) await api(path, { status }, "PATCH");
      else {
        const r = await api<Investigation>(path + "/investigate", {});
        choose(r.id);
      }
      put(await api<Case>(path));
      await refresh();
    } catch (e) {
      fail(errorText(e));
    } finally {
      lock("");
    }
  }
  if (!entry) return error ? <Problem text={error} /> : <Loading />;
  const report = entry.reports.find((r) => r.id === selected) || entry.reports[0];
  return (
    <>
      <button className="link crumb" onClick={() => go("alerts")}>
        All alerts
      </button>
      <PageHeading title={titleOf(entry)} text={"Detected " + date(entry.created_at)}>
        <Pill value={entry.severity} />
        <select
          aria-label="Investigation status"
          disabled={!!busy}
          value={entry.status}
          onChange={(e) => update(e.target.value)}
        >
          {["open", "investigating", "resolved"].map((s) => (
            <option key={s} value={s}>
              {words(s)}
            </option>
          ))}
        </select>
      </PageHeading>
      <Problem text={error} />
      <div className="caseGrid">
        <div className="stack">
          <Panel
            title="Risk assessment"
            action={
              <strong className="score">
                {entry.score}
                <small>/100</small>
              </strong>
            }
          >
            <div className="caseData">
              <span>
                Alert <Identifier value={entry.id} />
              </span>
              {entry.account_id && (
                <span>
                  Account <Identifier value={entry.account_id} />
                </span>
              )}
              <h3>Triggered rules</h3>
              {entry.rules.map((r) => (
                <div className="rule" key={r}>
                  <Fingerprint size={17} />
                  {ruleNames[r]}
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Linked transactions">
            {entry.transactions.length ? (
              entry.transactions.map((t) => (
                <button key={t.id} className="linked" onClick={() => inspect(t.id, id)}>
                  <span>
                    {words(t.kind)} · {money(t.amount_cents)}
                    <small>{short(t.id)}</small>
                  </span>
                  <span>
                    Ledger
                    <ChevronRight size={15} />
                  </span>
                </button>
              ))
            ) : (
              <Empty>No linked financial entries.</Empty>
            )}
          </Panel>
          <Panel title="Evidence timeline">
            <Timeline events={entry.events} />
          </Panel>
        </div>
        <Panel title="AI investigation" extra="workspace" action={<Sparkles size={20} />}>
          <div className="caseData">
            <p className="explain">
              {config.provider === "demo"
                ? "Demo provider · Deterministic report from recorded evidence."
                : "Live provider · Sends selected evidence to the configured model."}{" "}
              Advisory only. You control case status.
            </p>
            <button className="primary" disabled={!!busy} onClick={() => update()}>
              <Sparkles size={16} />
              {busy === "ai"
                ? "Analyzing evidence…"
                : report
                  ? "Generate new report"
                  : "Run investigation"}
            </button>
            {entry.reports.length > 1 && (
              <select
                aria-label="Saved report"
                value={report.id}
                onChange={(e) => choose(e.target.value)}
              >
                {entry.reports.map((r) => (
                  <option key={r.id} value={r.id}>
                    {date(r.created_at)} · {r.provider} · {r.id.slice(-6)}
                  </option>
                ))}
              </select>
            )}
            {report ? (
              <Output item={report} />
            ) : (
              <Empty>
                Run an investigation to review findings, alternative explanations and suggested checks.
              </Empty>
            )}
          </div>
        </Panel>
      </div>
    </>
  );
}
