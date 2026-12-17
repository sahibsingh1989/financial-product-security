import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Activity,
  ArrowDownLeft,
  ArrowLeftRight,
  ArrowUpRight,
  CirclePlus,
  Landmark,
  Plus,
  Search,
  ShieldAlert,
  Wallet,
  FlaskConical,
  ChevronRight,
} from "lucide-react";
import {
  api,
  type Data,
  type Account,
  type Payment,
  type Config,
  type Details,
  date,
  errorText,
  go,
  money,
  nameFor,
  short,
  words,
  Failure,
} from "./api";
import {
  Empty,
  Field,
  Identifier,
  Loading,
  Metric,
  Modal,
  PageHeading,
  Panel,
  Pill,
  Problem,
} from "./ui";
import { Volume } from "./Volume";

export type Action = "account" | "deposit" | "transfer" | "scenario";
type FinanceProps = {
  data: Data;
  config: Config;
  open: (action: Action) => void;
  inspect: (id: string) => void;
};
const iconSize = 18;

export function Overview({ data, config, open, inspect }: FinanceProps) {
  const { accounts, transactions, security } = data;
  const total = accounts.reduce((sum, a) => sum + a.balance_cents, 0);
  const alerts = security?.alerts.filter((a) => a.status === "open");
  const transfers = transactions.filter((t) => t.kind === "transfer");
  const scenario = config.demo && security && accounts.length >= 2 && (
    <section className="scenario">
      <FlaskConical size={20} />
      <div>
        <strong>{config.hosted ? "Try a flagged payment" : "Test the detection rules"}</strong>
        <span>
          {config.hosted
            ? "Confirm the transfer to open its alert, then run an investigation."
            : "Review a flagged transfer from posting to investigation."}
        </span>
      </div>
      <button className="secondary" onClick={() => open("scenario")}>
        Simulate large transfer
      </button>
    </section>
  );
  return (
    <>
      <PageHeading title="Overview" text="Balances and activity across your accounts.">
        <button className="secondary" disabled={!accounts.length} onClick={() => open("deposit")}>
          <Plus size={iconSize} />
          Deposit
        </button>
        <button className="primary" disabled={!accounts.length} onClick={() => open("transfer")}>
          <ArrowLeftRight size={iconSize} />
          New transfer
        </button>
      </PageHeading>
      <div className="metrics">
        <Metric brand icon={<Wallet size={19} />} label="Total balance" value={money(total)}>
          {accounts.length} {accounts.length === 1 ? "account" : "accounts"} · USD
        </Metric>
        <Metric
          icon={<Activity size={19} />}
          label="Transactions"
          value={transactions.length.toLocaleString()}
        >
          {transfers.length} transfers <span className="middot">·</span>{" "}
          {transactions.length - transfers.length} deposits
        </Metric>
        {alerts ? (
          <Metric icon={<ShieldAlert size={19} />} label="Open alerts" value={alerts.length}>
            <button className="link" onClick={() => go("alerts?status=open")}>
              Review alerts
            </button>
            <span className="dotSep" />{" "}
            {alerts.filter((a) => ["high", "critical"].includes(a.severity)).length} high or critical
          </Metric>
        ) : (
          <Metric
            icon={<Landmark size={19} />}
            label="Total deposits"
            value={money(
              transactions.filter((t) => t.kind === "deposit").reduce((s, t) => s + t.amount_cents, 0),
            )}
          >
            Across all accounts
          </Metric>
        )}
      </div>
      {config.hosted && scenario}
      <div className="overviewGrid">
        <Volume items={transactions} />
        <Panel
          title="My accounts"
          extra="accounts"
          action={
            !config.hosted && (
              <button className="link" onClick={() => open("account")}>
                <CirclePlus size={16} />
                Add
              </button>
            )
          }
        >
          {!accounts.length ? (
            <Empty>Add your first account to get started.</Empty>
          ) : (
            <div className="accountList">
              {accounts.map((a) => (
                <div className="accountRow" key={a.account_id}>
                  <span className="token">
                    <Landmark size={19} />
                  </span>
                  <div>
                    <strong>{a.owner}</strong>
                    <span>USD · •••• {a.account_id.slice(-4)}</span>
                  </div>
                  <b>{money(a.balance_cents)}</b>
                </div>
              ))}
            </div>
          )}
          <button className="link full" onClick={() => go("accounts")}>
            Manage accounts
          </button>
        </Panel>
      </div>
      {!config.hosted && scenario}
      <Panel
        title="Recent activity"
        extra="tablePanel"
        action={
          <button className="link" onClick={() => go("transactions")}>
            View all
          </button>
        }
      >
        <Transactions data={data} rows={transactions.slice(0, 5)} inspect={inspect} />
      </Panel>
    </>
  );
}

export function Accounts({ data, open, config }: FinanceProps) {
  return (
    <>
      <PageHeading title="Accounts" text="Manage your simulated USD accounts.">
        {!config.hosted && (
          <button className="primary" onClick={() => open("account")}>
            <Plus size={18} />
            New account
          </button>
        )}
      </PageHeading>
      <div className="accountCards">
        {data.accounts.map((a) => (
          <section className="panel acctCard" key={a.account_id}>
            <div className="panelHeading">
              <h2>{a.owner}</h2>
              <Landmark size={21} />
            </div>
            <Identifier value={a.account_id} />
            <strong>{money(a.balance_cents)}</strong>
            <span>Available balance · USD</span>
            <button className="link" onClick={() => go("transactions?q=" + a.account_id)}>
              See activity
            </button>
          </section>
        ))}
      </div>
      {!data.accounts.length ? (
        <Empty>Create an account to start.</Empty>
      ) : (
        <div className="actions">
          <button className="secondary" onClick={() => open("deposit")}>
            Deposit funds
          </button>
          <button className="primary" onClick={() => open("transfer")}>
            New transfer
          </button>
        </div>
      )}
    </>
  );
}

export function History({ data, open, inspect }: FinanceProps) {
  const [q, search] = useState(new URLSearchParams(location.hash.split("?")[1]).get("q") || "");
  const [filter, choose] = useState("");
  const rows = data.transactions.filter(
    (t) =>
      (filter === "" || t.kind === filter) &&
      [
        t.id,
        t.source_id,
        t.destination_id,
        nameFor(t.source_id, data.accounts),
        nameFor(t.destination_id, data.accounts),
      ]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  return (
    <>
      <PageHeading title="Transactions" text="Open a posting to inspect its ledger entries.">
        <button disabled={!data.accounts.length} className="primary" onClick={() => open("transfer")}>
          <ArrowLeftRight size={18} />
          New transfer
        </button>
      </PageHeading>
      <div className="filters">
        <label className="search">
          <Search size={17} />
          <input
            type="search"
            aria-label="Search transactions"
            value={q}
            onChange={(e) => search(e.target.value)}
            placeholder="Search by account or ID"
          />
        </label>
        <select value={filter} aria-label="Transaction type" onChange={(e) => choose(e.target.value)}>
          <option value="">All types</option>
          <option value="transfer">Transfers</option>
          <option value="deposit">Deposits</option>
        </select>
      </div>
      <section className="panel tablePanel">
        <Transactions rows={rows} data={data} inspect={inspect} />
      </section>
    </>
  );
}

function Transactions({
  data,
  rows,
  inspect,
}: {
  data: Data;
  rows: Payment[];
  inspect: (id: string) => void;
}) {
  return !rows.length ? (
    <Empty>No transactions to show.</Empty>
  ) : (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Transaction</th>
            <th>From</th>
            <th>To</th>
            <th>Date & time</th>
            <th>Status</th>
            <th className="right">Amount</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id} onClick={() => inspect(t.id)}>
              <td>
                <button className="tableLink">
                  <span className={"token " + t.kind}>
                    {t.kind === "deposit" ? <ArrowDownLeft size={17} /> : <ArrowUpRight size={17} />}
                  </span>
                  {words(t.kind)}
                </button>
              </td>
              <td>{nameFor(t.source_id, data.accounts)}</td>
              <td>{nameFor(t.destination_id, data.accounts)}</td>
              <td>{date(t.created_at)}</td>
              <td>
                <Pill value={t.status} />
              </td>
              <td className="right amount">{money(t.amount_cents)}</td>
              <td>
                <ChevronRight size={15} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Ledger({
  id,
  accounts,
  close,
  alertId,
}: {
  id: string;
  accounts: Account[];
  close: () => void;
  alertId?: string;
}) {
  const [detail, set] = useState<Details | null>(null),
    [error, fail] = useState("");
  useEffect(() => {
    api<Details>((alertId ? "/security/alerts/" + alertId : "") + "/transactions/" + id)
      .then(set)
      .catch((e) => fail(errorText(e)));
  }, [id, alertId]);
  return (
    <Modal title="Transaction details" onClose={close}>
      <Problem text={error} />
      {!detail ? (
        !error && <Loading />
      ) : (
        <>
          <div className="ledgerHead">
            <strong>{money(detail.amount_cents)}</strong>
            <Pill value={detail.status} />
          </div>
          <p>
            {words(detail.kind)} · {date(detail.created_at)}
          </p>
          <Identifier value={detail.id} />
          <h3>Ledger entries</h3>
          {detail.entries.map((e) => (
            <div key={e.id} className="leg">
              <div>
                <b>{nameFor(e.account_id, accounts)}</b>
                <Identifier value={e.id} />
              </div>
              <strong className={e.change_cents > 0 ? "positive" : ""}>
                {e.change_cents > 0 ? "+" : ""}
                {money(e.change_cents)}
              </strong>
            </div>
          ))}
          <div className="leg">
            <strong>Net change</strong>
            <strong>{money(detail.entries.reduce((v, e) => v + e.change_cents, 0))}</strong>
          </div>
          {detail.alerts?.map((a) => (
            <button
              key={a}
              className="link"
              onClick={() => {
                close();
                go("alerts/" + a);
              }}
            >
              Review linked alert {short(a)}
            </button>
          ))}
        </>
      )}
    </Modal>
  );
}

export function Operation({
  action,
  data,
  config,
  done,
  close,
}: {
  action: Action;
  data: Data;
  config: Config;
  done: (id?: string) => Promise<void>;
  close: () => void;
}) {
  const { accounts } = data;
  const scenario = action === "scenario",
    transfer = scenario || action === "transfer";
  const [source, from] = useState(accounts[0]?.account_id || ""),
    [target, to] = useState(accounts[transfer ? 1 : 0]?.account_id || "external");
  const [amount, change] = useState(
    scenario ? (Math.max(config.large_cents, 750000) / 100).toFixed(2) : "",
  );
  const [error, fail] = useState(""),
    [busy, lock] = useState(false);
  const [pending, setPending] = useState(false);
  const [recipient, setRecipient] = useState("");
  const key = useRef("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const values = new FormData(e.currentTarget);
    const path = transfer ? "/transfers" : action === "deposit" ? "/deposits" : "/accounts";
    fail("");
    lock(true);
    try {
      let result: Payment | undefined;
      if (action === "account") {
        await api("/accounts", { owner: values.get("owner"), currency: "USD" });
      } else {
        const [d, c = ""] = amount.split(".");
        const cents = Number(d) * 100 + Number(c.padEnd(2, "0"));
        if (!/^\d{1,7}(\.\d{1,2})?$/.test(amount) || cents < 1 || cents > 100000000)
          throw new Error("Enter $0.01 to $1,000,000.00 with up to two decimal places.");
        const destination = target === "external" ? recipient.trim() : target;
        if (transfer && source === destination)
          throw new Error("Select a different destination account.");
        if (!key.current) key.current = crypto.randomUUID();
        result = await api<Payment>(
          path,
          {
            destination_id: destination,
            amount_cents: cents,
            ...(transfer ? { source_id: source } : {}),
          },
          "POST",
          key.current,
        );
      }
      await done(result?.id);
    } catch (err) {
      if (action !== "account" && err instanceof Failure && (err.status === 0 || err.status >= 500)) {
        setPending(true);
        fail(
          "Posting unconfirmed. Retry here with the same key or check transaction history before starting another payment.",
        );
      } else {
        fail(errorText(err));
        setPending(false);
        key.current = "";
      }
    } finally {
      lock(false);
    }
  }
  return (
    <Modal
      title={
        {
          scenario: "Simulate large transfer",
          transfer: "New transfer",
          deposit: "Simulated deposit",
          account: "New account",
        }[action]
      }
      onClose={() => {
        if (!busy) close();
      }}
    >
      <p>
        {scenario
          ? "This posts a simulated transfer. The large transaction rule starts at " +
            money(config.large_cents) +
            "."
          : "Simulated funds only. No real money moves."}
      </p>
      <form onSubmit={submit}>
        <fieldset disabled={busy || pending}>
          {action === "account" ? (
            <Field label="Account name">
              <input name="owner" required maxLength={100} placeholder="Reserve account" />
            </Field>
          ) : (
            <>
              {transfer && (
                <Field label="From">
                  <select
                    value={source}
                    onChange={(e) => {
                      from(e.target.value);
                      if (e.target.value === target)
                        to(
                          accounts.find((a) => a.account_id !== e.target.value)?.account_id ||
                            "external",
                        );
                    }}
                  >
                    {accounts.map((a) => (
                      <option key={a.account_id} value={a.account_id}>
                        {a.owner} · {money(a.balance_cents)}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
              <Field label="To">
                <select value={target} onChange={(e) => to(e.target.value)}>
                  {accounts
                    .filter((a) => !transfer || a.account_id !== source)
                    .map((a) => (
                      <option key={a.account_id} value={a.account_id}>
                        {a.owner} · {a.account_id.slice(-4)}
                      </option>
                    ))}
                  {transfer && !config.hosted && <option value="external">Another account by ID</option>}
                </select>
              </Field>
              {target === "external" && (
                <Field label="Recipient account ID">
                  <input
                    value={recipient}
                    onChange={(e) => setRecipient(e.target.value)}
                    pattern="acc_[a-f0-9]{32}"
                    required
                    placeholder="acc_…"
                  />
                </Field>
              )}
              <Field label="Amount (USD)">
                <input
                  required
                  value={amount}
                  onChange={(e) => change(e.target.value)}
                  inputMode="decimal"
                  placeholder="0.00"
                />
              </Field>
            </>
          )}
        </fieldset>
        <Problem text={error} />
        <button className="primary" disabled={busy}>
          {busy
            ? "Submitting…"
            : pending
              ? "Retry same request"
              : action === "account"
                ? "Create account"
                : transfer
                  ? "Confirm transfer"
                  : "Confirm deposit"}
        </button>
      </form>
    </Modal>
  );
}
