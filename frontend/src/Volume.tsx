import { useState } from "react";
import { type Payment, money } from "./api";
import { Panel, Empty } from "./ui";

const dayKey = (d: Date) => d.toLocaleDateString("en-CA");
const label = (d: Date) => d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
const compact = (n: number) =>
  new Intl.NumberFormat("en-US", {
    notation: "compact",
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 1,
  }).format(n / 100);

export function Volume({ items }: { items: Payment[] }) {
  const [period, range] = useState(14);
  const [hover, highlight] = useState<number | null>(null);
  const today = new Date();
  const days = Array.from({ length: period }, (_, i) => {
    const d = new Date(today);
    d.setDate(today.getDate() - period + 1 + i);
    return d;
  });
  const amounts = days.map((d) =>
    items.reduce(
      (sum, t) => (dayKey(new Date(t.created_at)) === dayKey(d) ? sum + t.amount_cents : sum),
      0,
    ),
  );
  const total = amounts.reduce((a, b) => a + b, 0),
    max = Math.max(...amounts, 100);
  const unit = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.ceil(max / (4 * unit)) * unit;
  const pts = amounts.map((amount, i) => [(i * 600) / (period - 1), 166 - (amount * 160) / (step * 4)]);
  let curve = "M " + pts[0].join(" ");
  pts.slice(1).forEach(([x, y], i) => {
    const [prevX, prevY] = pts[i];
    const middle = (x + prevX) / 2;
    curve += ` C ${middle} ${prevY} ${middle} ${y} ${x} ${y}`;
  });
  const idx = hover ?? period - 1;
  return (
    <Panel
      title="Transaction volume"
      extra="volume"
      action={
        <div className="range">
          {[7, 14, 30].map((d) => (
            <button
              key={d}
              aria-pressed={d === period}
              onClick={() => {
                range(d);
                highlight(null);
              }}
            >
              {d}D
            </button>
          ))}
        </div>
      }
    >
      <div className="chartSummary">
        <strong>{money(total)}</strong>
        <span>Gross volume · {period} days</span>
      </div>
      {!total ? (
        <Empty>No postings in this period</Empty>
      ) : (
        <div className="chart">
          <div className="axis">
            {[4, 3, 2, 1, 0].map((v) => (
              <span key={v}>{compact(v * step)}</span>
            ))}
          </div>
          <div
            className="plot"
            tabIndex={0}
            role="slider"
            aria-label="Daily volume"
            aria-valuemin={1}
            aria-valuemax={period}
            aria-valuenow={idx + 1}
            aria-valuetext={label(days[idx]) + ", " + money(amounts[idx])}
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                e.preventDefault();
                highlight(Math.max(0, Math.min(period - 1, idx + (e.key === "ArrowLeft" ? -1 : 1))));
              }
            }}
            onBlur={() => highlight(null)}
            onPointerLeave={() => highlight(null)}
            onPointerMove={(e) => {
              const box = e.currentTarget.getBoundingClientRect();
              highlight(
                Math.max(
                  0,
                  Math.min(period - 1, Math.round(((e.clientX - box.left) / box.width) * (period - 1))),
                ),
              );
            }}
          >
            <svg viewBox="0 0 600 172" preserveAspectRatio="none" aria-hidden="true">
              <defs>
                <linearGradient id="area" x1="0%" y1="0%" x2="0%" y2="100%">
                  <stop stopColor="#7268e8" stopOpacity=".26" />
                  <stop offset="100%" stopColor="#7268e8" stopOpacity=".01" />
                </linearGradient>
              </defs>
              {[6, 46, 86, 126, 166].map((y) => (
                <path key={y} stroke="#e5e7ee" strokeDasharray="4 4" d={`M0 ${y} H600`} />
              ))}
              <path fill="url(#area)" d={curve + " V166 H0 Z"} />
              <path
                fill="none"
                stroke="#6259dc"
                vectorEffect="non-scaling-stroke"
                strokeLinejoin="round"
                strokeWidth="2.6"
                d={curve}
              />
              {hover !== null && (
                <path stroke="#7168eb" strokeDasharray="3 3" d={`M${pts[idx][0]} 4 V166`} />
              )}
            </svg>
            <i
              className="point"
              style={{ left: pts[idx][0] / 6 + "%", top: pts[idx][1] / 1.72 + "%" }}
            />
            {hover !== null && (
              <span
                className="tooltip"
                style={{ left: Math.min(78, Math.max(22, pts[idx][0] / 6)) + "%" }}
              >
                {label(days[idx])} · {money(amounts[idx])}
              </span>
            )}
            <div className="dates">
              {Array.from({ length: 5 }, (_, i) => (
                <span key={i}>{label(days[Math.round((i * (period - 1)) / 4)])}</span>
              ))}
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}
