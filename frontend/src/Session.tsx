import { useState, type FormEvent } from "react";
import {
  ShieldCheck,
  Eye,
  EyeOff,
  Fingerprint,
  ArrowRight,
  ArrowLeftRight,
  ShieldAlert,
  BookOpenCheck,
  LoaderCircle,
  Timer,
} from "lucide-react";
import { api, errorText, type Config, type User } from "./api";
import { Field, Logo, Problem, Waves } from "./ui";

export function Session({
  config,
  enter,
  message,
}: {
  config: Config;
  enter: (user: User) => void;
  message: string;
}) {
  const [register, mode] = useState(false),
    [show, toggle] = useState(false),
    [busy, setBusy] = useState(""),
    [error, setError] = useState(message);
  async function submit(action: string, e?: FormEvent<HTMLFormElement>) {
    e?.preventDefault();
    if (busy) return;
    const payload = e ? Object.fromEntries(new FormData(e.currentTarget)) : {};
    setBusy(action);
    setError("");
    try {
      const identity = await api<User>("/auth/" + action, payload);
      if (config.hosted) location.hash = "overview";
      enter(identity);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }
  return (
    <main className="auth">
      <aside className="hero">
        <Logo />
        <div>
          <span className="heroCode">Finance & security</span>
          <h1>
            Trace every
            <br />
            transaction.
          </h1>
          <p>Review accounts, verify ledger entries, and investigate the activity behind each alert.</p>
        </div>
        <Waves id="heroArt" />
        <div className="footnote">
          <ShieldCheck size={17} /> Simulated funds only
        </div>
      </aside>
      <section className="login">
        <Logo />
        {config.hosted ? (
          <div className="loginBox invitation">
            <div className="duration">
              <Timer size={15} /> Two-minute walkthrough
            </div>
            <h1>Investigate a transfer</h1>
            <p>Step into the analyst role with a private set of simulated accounts.</p>
            <ol className="tour">
              <li>
                <span className="token">
                  <ArrowLeftRight size={19} />
                </span>
                <div>
                  <strong>Move simulated funds</strong>
                  <p>Post a transfer and verify both ledger entries.</p>
                </div>
              </li>
              <li>
                <span className="token">
                  <ShieldAlert size={19} />
                </span>
                <div>
                  <strong>Trigger a security alert</strong>
                  <p>See which rules fired and how they scored it.</p>
                </div>
              </li>
              <li>
                <span className="token">
                  <BookOpenCheck size={19} />
                </span>
                <div>
                  <strong>Review the evidence</strong>
                  <p>Compare a simulated AI report with its sources.</p>
                </div>
              </li>
            </ol>
            <Problem text={error} />
            <button className="primary wide" disabled={!!busy} onClick={() => submit("demo")}>
              {busy ? (
                <>
                  <LoaderCircle size={18} className="spin" />
                  Preparing your workspace…
                </>
              ) : (
                <>
                  Open analyst demo
                  <ArrowRight size={18} />
                </>
              )}
            </button>
            <p className="hint">
              No sign-up required. Your session lasts {config.session_minutes} minutes.
              <br />
              All activity is temporary and uses simulated funds.
            </p>
          </div>
        ) : (
          <div className="loginBox">
            <h1>{register ? "Create an account" : "Welcome back"}</h1>
            <p>
              {register
                ? "Start with a personal workspace for simulated funds."
                : "Sign in to your Meridian workspace."}
            </p>
            <form onSubmit={(e) => submit(register ? "register" : "login", e)}>
              <Field label="Username">
                <input
                  name="username"
                  autoComplete="username"
                  required
                  minLength={3}
                  maxLength={48}
                  pattern="[A-Za-z0-9._\-]{3,48}"
                  placeholder="Your username"
                />
                {register && <small>3–48 letters, digits, periods, hyphens or underscores</small>}
              </Field>
              <Field label="Password">
                <div className="password">
                  <input
                    name="password"
                    type={show ? "text" : "password"}
                    minLength={12}
                    maxLength={128}
                    required
                    autoComplete={register ? "new-password" : "current-password"}
                    placeholder={register ? "12–128 characters" : "Your password"}
                  />
                  <button
                    type="button"
                    className="icon"
                    aria-label={show ? "Hide password" : "Show password"}
                    onClick={() => toggle(!show)}
                  >
                    {show ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </Field>
              <Problem text={error} />
              <button className="primary" disabled={!!busy}>
                {busy && busy !== "demo" ? "Please wait…" : register ? "Register" : "Sign in"}
              </button>
            </form>
            <p className="switch">
              {register ? "Already registered?" : "New to Meridian?"}{" "}
              <button
                className="link"
                onClick={() => {
                  mode(!register);
                  setError("");
                }}
              >
                {register ? "Sign in" : "Create account"}
              </button>
            </p>
            {config.demo && (
              <>
                <div className="separator">Development demo</div>
                <button className="secondary wide" disabled={!!busy} onClick={() => submit("demo")}>
                  <Fingerprint size={19} />
                  {busy === "demo" ? "Opening…" : "Open analyst demo"}
                </button>
                <p className="hint">
                  Explore seeded accounts and alerts with{" "}
                  {config.provider === "demo" ? "a simulated AI assistant" : "a connected AI provider"}.
                </p>
              </>
            )}
          </div>
        )}
      </section>
    </main>
  );
}
