import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Copy, LoaderCircle, X, Inbox } from "lucide-react";
import { short, words } from "./api";

export function Logo() {
  return (
    <div className="logo">
      <img src="/assets/mark.svg" alt="" />
      Meridian
    </div>
  );
}
export function Waves({ id }: { id: string }) {
  return (
    <svg className="waves" viewBox="0 0 660 300" preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#8c8cff" stopOpacity=".05" />
          <stop offset=".65" stopColor="#b3a5ff" stopOpacity=".85" />
          <stop offset="1" stopColor="#67d6fb" />
        </linearGradient>
      </defs>
      {Array.from({ length: 40 }, (_, i) => (
        <path
          key={i}
          d={`M -5 ${256 + i * 3} C 160 ${185 + i * 5} 325 ${385 - i * 5} 446 ${206 + i * 0.8} S 596 ${-98 + i * 8} 700 ${100 + i * 4}`}
          fill="none"
          stroke={`url(#${id})`}
          strokeWidth="1.15"
          opacity=".68"
        />
      ))}
    </svg>
  );
}
export function Loading({ text = "Loading workspace…" }: { text?: string }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle className="spin" size={19} />
      {text}
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={24} />
      {children}
    </div>
  );
}
export function Problem({ text }: { text: string }) {
  return text ? (
    <p className="error" role="alert">
      {text}
    </p>
  ) : null;
}
export function Pill({ value }: { value: string }) {
  return <span className={"pill " + value}>{words(value)}</span>;
}
export function Identifier({ value }: { value: string }) {
  const [copied, set] = useState(false);
  return (
    <button
      className="ref"
      title={value}
      aria-label={"Copy " + value}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          set(true);
          setTimeout(() => set(false), 1400);
        } catch {
          window.prompt("Copy this identifier", value);
        }
      }}
    >
      {copied ? "Copied" : short(value)}
      {copied ? <Check size={13} /> : <Copy size={13} />}
    </button>
  );
}
export function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="dialogBody">
        <div className="panelHeading">
          <h2 id="dialog-title">{title}</h2>
          <button aria-label="Close" className="icon" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function PageHeading({
  title,
  text,
  children,
}: {
  title: string;
  text: string;
  children?: ReactNode;
}) {
  return (
    <div className="pageHeading">
      <div>
        <h1>{title}</h1>
        <p>{text}</p>
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
export function Panel({
  title,
  action,
  children,
  extra = "",
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
  extra?: string;
}) {
  return (
    <section className={"panel " + extra}>
      <div className="panelHeading">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}
export function Metric({
  label,
  value,
  children,
  icon,
  brand = false,
}: {
  label: string;
  value: ReactNode;
  children: ReactNode;
  icon: ReactNode;
  brand?: boolean;
}) {
  return (
    <section className={"metric panel" + (brand ? " brandCard" : "")}>
      {brand && <Waves id="ribbon" />}
      <div className="metricHead">
        {icon}
        {label}
      </div>
      <strong>{value}</strong>
      <div className="metricFooter">{children}</div>
    </section>
  );
}
