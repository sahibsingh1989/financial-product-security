export type User = { id: string; username: string; role: "analyst" | "admin" | "customer" };
export type Config = {
  demo: boolean;
  hosted: boolean;
  returning: boolean;
  session_minutes: number;
  provider: "demo" | "compatible";
  large_cents: number;
};
export type Account = { account_id: string; owner: string; balance_cents: number; currency: "USD" };
export type Payment = {
  id: string;
  created_at: string;
  amount_cents: number;
  kind: "deposit" | "transfer";
  source_id: string;
  destination_id: string;
  status: "posted";
};
export type Details = Payment & {
  entries: { id: string; account_id: string; change_cents: number }[];
  alerts?: string[];
};
export type Severity = "critical" | "high" | "medium" | "low";
export const levels: Severity[] = ["critical", "high", "medium", "low"];
export type Alert = {
  id: string;
  event_id: string;
  transaction_id: string | null;
  account_id: string | null;
  status: "open" | "investigating" | "resolved";
  rules: string[];
  created_at: string;
  score: number;
  severity: Severity;
};
export type Audit = {
  id: string;
  kind: string;
  outcome: string;
  created_at: string;
  resource_id: string | null;
  actor_id: string | null;
  correlation_id: string;
  amount_cents: number | null;
  transaction_id: string | null;
};
export type Investigation = {
  id: string;
  provider: "demo" | "compatible";
  model: string;
  alert_id: string;
  created_at: string;
  report: {
    summary: string;
    concern: string;
    risk_assessment: string;
    findings: { observation: string; references: string[] }[];
    alternatives: string[];
    next_steps: string[];
    limitations: string;
  };
};
export type Security = { alerts: Alert[]; events: Audit[]; reports: Investigation[] };
export type Case = Alert & { events: Audit[]; transactions: Payment[]; reports: Investigation[] };
export type Data = { accounts: Account[]; transactions: Payment[]; security: Security | null };
export class Failure extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  key?: string,
): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "Meridian" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(38000),
    });
  } catch {
    throw new Failure(0, "Connection interrupted. Check the server and retry.");
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/"))
      window.dispatchEvent(new Event("expired"));
    const error = await response.json().catch(() => null);
    throw new Failure(response.status, error?.detail || "Unable to complete the request.");
  }
  if (response.status === 204) return undefined as T;
  try {
    return await response.json();
  } catch {
    throw new Failure(0, "Incomplete server response. Check the server and retry.");
  }
}

export const money = (cents: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
export const date = (stamp: string) =>
  new Date(stamp).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const short = (id: string) => (id.length < 15 ? id : id.slice(0, 8) + "…" + id.slice(-5));
export const words = (s: string) => s.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase());
export const nameFor = (id: string, accounts: Account[]) =>
  id === "system_funding"
    ? "Simulation funding"
    : accounts.find((a) => a.account_id === id)?.owner || short(id);
export const ruleNames: Record<string, string> = {
  large_amount: "Large transaction",
  rapid_transfers: "Rapid transfers",
  fast_outflow: "Rapid outflow after deposit",
  failed_logins: "Repeated login failures",
  repeated_denials: "Repeated access denials",
  replayed_request: "Repeated payment request",
  key_conflict: "Conflicting payment request",
};
export const titleOf = (a: Alert) => ruleNames[a.rules[0]] || words(a.rules[0]);
export const go = (route: string) => {
  window.location.hash = route;
};
export const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Something went wrong. Please try again.";
