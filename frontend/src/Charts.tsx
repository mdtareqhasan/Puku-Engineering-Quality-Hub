// Small, dependency-free SVG/div charts themed by CSS variables.
// Data is ALWAYS real API data passed in by callers — these components invent nothing.

export const PALETTE = ["#a855f7", "#7c3aed", "#d946ef", "#22d3ee", "#34d399", "#f59e0b", "#f472b6", "#64748b"];

export type Series = { label: string; data: number[] };

/** Multi-series line chart (SVG). Axes auto-scale with padding. */
export function LineChart({
  series,
  unit = "",
  height = 200,
  emptyText = "No data points yet.",
}: {
  series: Series[];
  unit?: string;
  height?: number;
  emptyText?: string;
}) {
  const all = series.flatMap((s) => s.data).filter((v) => Number.isFinite(v));
  if (!all.length) return <div className="empty">{emptyText}</div>;
  const W = 640;
  const H = 220;
  const padL = 44;
  const padR = 12;
  const padT = 12;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  let min = Math.min(...all);
  let max = Math.max(...all);
  if (min === max) { min -= 1; max += 1; }
  const span = max - min;
  min -= span * 0.08;
  max += span * 0.08;
  const x = (i: number, n: number) => padL + (n <= 1 ? plotW / 2 : (i * plotW) / (n - 1));
  const y = (v: number) => padT + plotH - ((v - min) / (max - min)) * plotH;
  const fmtTick = (v: number) => (Math.abs(v) >= 100 ? Math.round(v).toString() : v.toFixed(2));

  return (
    <svg className="chart-svg" viewBox={`0 0 ${W} ${H}`} style={{ maxHeight: height }} role="img" aria-label="Line chart">
      {[0, 0.5, 1].map((t) => {
        const value = min + (max - min) * t;
        const yy = y(value);
        return (
          <g key={t}>
            <line x1={padL} x2={W - padR} y1={yy} y2={yy} className="chart-grid" />
            <text x={padL - 6} y={yy + 4} textAnchor="end" className="chart-label">{fmtTick(value)}{unit}</text>
          </g>
        );
      })}
      {series.map((s, si) => {
        const color = PALETTE[si % PALETTE.length];
        const points = s.data.map((v, i) => `${x(i, s.data.length)},${y(v)}`).join(" ");
        const last = s.data[s.data.length - 1];
        return (
          <g key={si}>
            {s.data.length > 1 && <polyline points={points} fill="none" stroke={color} strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" />}
            {s.data.map((v, i) => <circle key={i} cx={x(i, s.data.length)} cy={y(v)} r="3" fill={color} />)}
            {last !== undefined && (
              <text x={x(s.data.length - 1, s.data.length)} y={y(last) - 8} textAnchor="middle" className="chart-label" fill={color}>
                {s.label}: {fmtTick(last)}{unit}
              </text>
            )}
          </g>
        );
      })}
      <text x={padL} y={H - 6} className="chart-label">first → latest</text>
    </svg>
  );
}

export type BarDatum = { label: string; value: number; display?: string };

/** Horizontal bar list (divs, accessible text alongside). */
export function BarList({ data, unit = "", emptyText = "No data yet." }: { data: BarDatum[]; unit?: string; emptyText?: string }) {
  if (!data.length) return <div className="empty">{emptyText}</div>;
  const max = Math.max(...data.map((d) => Math.abs(d.value)), 0.000001);
  return (
    <div>
      {data.map((d, i) => (
        <div className="bar-row" key={`${d.label}-${i}`}>
          <div className="bar-name" title={d.label}><strong>{d.label}</strong></div>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${Math.max((Math.abs(d.value) / max) * 100, 1.5)}%`, background: PALETTE[i % PALETTE.length] }} />
          </div>
          <div className="bar-value">{d.display ?? `${d.value}${unit}`}</div>
        </div>
      ))}
    </div>
  );
}

export type DonutSegment = { label: string; value: number };

/** Dotted micro-bars (reference-dashboard style sparklines). Real values only. */
export function MicroBars({ data, color = "#a855f7", rows = 6 }: { data: number[]; color?: string; rows?: number }) {
  const values = data.filter((v) => Number.isFinite(v)).slice(-48);
  if (!values.length) return null;
  const max = Math.max(...values, 0.000001);
  return (
    <div className="micro-bars" aria-hidden="true">
      {values.map((v, i) => {
        const filled = Math.round((Math.abs(v) / max) * rows);
        return (
          <div className="micro-col" key={i}>
            {Array.from({ length: rows }).map((_, r) => (
              <span key={r} className="micro-dot" style={{ background: color, opacity: r < filled ? 1 : 0.14 }} />
            ))}
          </div>
        );
      })}
    </div>
  );
}

/** Circular progress ring for a 0-100 percentage (real value from caller). */
export function RingGauge({
  percent,
  label,
  sublabel,
  color = "#a855f7",
  size = 150,
}: {
  percent: number;
  label: string;
  sublabel?: string;
  color?: string;
  size?: number;
}) {
  const p = Math.max(0, Math.min(100, percent));
  const R = 52;
  const C = 2 * Math.PI * R;
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
      <svg width={size} height={size} viewBox="0 0 140 140" role="img" aria-label={`${label} ${Math.round(p)} percent`}>
        <circle cx="70" cy="70" r={R} fill="none" strokeWidth="13" style={{ stroke: "var(--border)" }} />
        <circle
          cx="70" cy="70" r={R}
          fill="none"
          stroke={color}
          strokeWidth="13"
          strokeLinecap="round"
          strokeDasharray={C}
          strokeDashoffset={C - (p / 100) * C}
          transform="rotate(-90 70 70)"
          className="ring-arc"
          style={{ filter: `drop-shadow(0 0 6px ${color})` }}
        />
        <text x="70" y="72" textAnchor="middle" fontSize="24" className="gauge-center">{Math.round(p)}%</text>
        <text x="70" y="90" textAnchor="middle" fontSize="10" className="gauge-sub">{label}</text>
      </svg>
      {sublabel && <div className="muted" style={{ textAlign: "center" }}>{sublabel}</div>}
    </div>
  );
}

/** Semicircular segmented arc gauge (SLA-style, reference image 1). */
export function ArcGauge({ segments, centerTop, centerBottom }: { segments: DonutSegment[]; centerTop: string; centerBottom?: string }) {
  const total = segments.reduce((sum, s) => sum + Math.max(s.value, 0), 0);
  if (total <= 0) return <div className="empty">No data yet.</div>;
  const d = "M 22 100 A 78 78 0 0 1 178 100";
  let offset = 0;
  return (
    <div>
      <svg viewBox="0 0 200 116" className="chart-svg" role="img" aria-label="Arc gauge">
        <path d={d} pathLength={100} fill="none" strokeWidth="16" style={{ stroke: "var(--border)" }} />
        {segments.map((s, i) => {
          const frac = (Math.max(s.value, 0) / total) * 100;
          const el = (
            <path
              key={i}
              d={d}
              pathLength={100}
              fill="none"
              stroke={PALETTE[i % PALETTE.length]}
              strokeWidth="16"
              strokeLinecap="round"
              strokeDasharray={`${Math.max(frac - 2, 0)} ${100 - Math.max(frac - 2, 0)}`}
              strokeDashoffset={-offset}
              style={{ filter: `drop-shadow(0 0 5px ${PALETTE[i % PALETTE.length]})` }}
            />
          );
          offset += frac;
          return el;
        })}
        <text x="100" y="76" textAnchor="middle" fontSize="21" fontWeight="800" className="gauge-center">{centerTop}</text>
        {centerBottom && <text x="100" y="94" textAnchor="middle" fontSize="10.5" className="gauge-sub">{centerBottom}</text>}
      </svg>
      <div className="donut-legend" style={{ marginTop: 4 }}>
        {segments.map((s, i) => (
          <div key={s.label} style={{ display: "flex", justifyContent: "space-between" }}>
            <span><span className="donut-swatch" style={{ background: PALETTE[i % PALETTE.length] }} />{s.label}</span>
            <strong style={{ color: "var(--text)" }}>{s.value} ({Math.round((s.value / total) * 100)}%)</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Donut chart (SVG stroke segments) with legend. */
export function Donut({ segments, emptyText = "No data yet." }: { segments: DonutSegment[]; emptyText?: string }) {
  const total = segments.reduce((sum, s) => sum + Math.max(s.value, 0), 0);
  if (total <= 0) return <div className="empty">{emptyText}</div>;
  const R = 52;
  const C = 2 * Math.PI * R;
  let offset = 0;
  return (
    <div className="donut-wrap">
      <svg width="140" height="140" viewBox="0 0 140 140" role="img" aria-label="Donut chart">
        <circle cx="70" cy="70" r={R} fill="none" stroke="var(--border)" strokeWidth="16" />
        {segments.map((s, i) => {
          const frac = Math.max(s.value, 0) / total;
          const dash = frac * C;
          const el = (
            <circle
              key={i}
              cx="70" cy="70" r={R}
              fill="none"
              stroke={PALETTE[i % PALETTE.length]}
              strokeWidth="16"
              strokeDasharray={`${Math.max(dash - 2, 0)} ${C - Math.max(dash - 2, 0)}`}
              strokeDashoffset={-offset}
              transform="rotate(-90 70 70)"
            />
          );
          offset += dash;
          return el;
        })}
        <text x="70" y="66" textAnchor="middle" fontSize="20" fontWeight="700" fill="var(--text)">{total}</text>
        <text x="70" y="84" textAnchor="middle" fontSize="10" fill="var(--muted)">total</text>
      </svg>
      <div className="donut-legend">
        {segments.map((s, i) => (
          <div key={s.label}>
            <span className="donut-swatch" style={{ background: PALETTE[i % PALETTE.length] }} />
            {s.label}: <strong style={{ color: "var(--text)" }}>{s.value}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}
