import { useState, type MouseEvent } from "react";
import type { Point } from "./api";
import { num, usd } from "./format";

export interface Series { name: string; color: string; points: Point[] }
export interface Marker { date: string; value: number; color: string; label: string }

const W = 1000, L = 64, R = 12, T = 10, B = 24;
const time = (d: string) => new Date(d + "T00:00:00Z").getTime();

/** A line chart drawn as SVG, with a hover readout. Dates are "YYYY-MM-DD". */
export function Chart({ series, log = false, money = true, markers = [], height = 280 }:
  { series: Series[]; log?: boolean; money?: boolean; markers?: Marker[]; height?: number }) {
  const [hover, setHover] = useState<string | null>(null);
  const all = series.flatMap(s => s.points);
  if (new Set(all.map(p => p[0])).size < 2)
    return <div className="chart note">The chart appears once there are two different days to show.</div>;

  const f = (v: number) => (log ? Math.log10(v) : v);
  const xs = all.map(p => time(p[0])), ys = all.map(p => f(p[1]));
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.05; y0 -= pad; y1 += pad;
  const X = (d: string) => L + (time(d) - x0) / (x1 - x0) * (W - L - R);
  const Y = (v: number) => T + (1 - (f(v) - y0) / (y1 - y0)) * (height - T - B);
  const fmt = (v: number) => (money ? usd(v) : num(v));

  const ticks = [0, 1, 2, 3, 4].map(i => { const y = y0 + (y1 - y0) * i / 4; return log ? 10 ** y : y; });
  const years: number[] = [];
  for (let y = new Date(x0).getUTCFullYear() + 1; y <= new Date(x1).getUTCFullYear(); y++) years.push(y);
  const longest = series.reduce((a, s) => (s.points.length > a.points.length ? s : a));

  function move(e: MouseEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - box.left) / box.width * W;
    let best = longest.points[0];
    for (const p of longest.points) if (Math.abs(X(p[0]) - x) < Math.abs(X(best[0]) - x)) best = p;
    setHover(best[0]);
  }
  const readout = hover && `${hover}: ` + series
    .map(s => { const p = s.points.find(q => q[0] === hover); return p ? `${s.name} ${fmt(p[1])}` : null; })
    .filter(Boolean).join(" · ");

  return (
    <div className="chart">
      <div className="legend">
        {series.map(s => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}
        <span>{readout}</span>
      </div>
      <svg viewBox={`0 0 ${W} ${height}`} width="100%" onMouseMove={move} onMouseLeave={() => setHover(null)}>
        {ticks.map(v => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="#eef0f3" />
            <text x={L - 6} y={Y(v) + 4} textAnchor="end">{fmt(v)}</text>
          </g>
        ))}
        {years.map(y => <text key={y} x={X(`${y}-01-01`)} y={height - 6} textAnchor="middle">{y}</text>)}
        {series.map(s => (
          <polyline key={s.name} fill="none" stroke={s.color} strokeWidth={1.6}
            points={s.points.map(p => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(" ")} />
        ))}
        {markers.map(m => (
          <circle key={m.date + m.label} cx={X(m.date)} cy={Y(m.value)} r={5} fill={m.color} stroke="#fff" strokeWidth={1.5}>
            <title>{m.label}</title>
          </circle>
        ))}
        {hover && <line x1={X(hover)} x2={X(hover)} y1={T} y2={height - B} stroke="#c9ced6" />}
      </svg>
    </div>
  );
}
