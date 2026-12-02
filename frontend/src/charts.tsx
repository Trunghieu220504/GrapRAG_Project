import React, {useState} from 'react';

// Categorical slots 1-4 of the reference palette (validated: node scripts/validate_palette.js ... --mode light).
// Slots 2-4 are below 3:1 on white, so every chart ships direct labels and a table view.
export const SERIES = {blue: '#257de0', orange: '#f47230', aqua: '#00b894', yellow: '#f2a600'};
const INK = '#191919', INK2 = '#666666', GRID = '#e7e7e7', AXIS = '#c2c2c2';

export const pct = (v: number | null | undefined, digits = 1) =>
  v == null ? '—' : (v * 100).toFixed(digits).replace('.', ',') + '%';
export const num = (v: number | null | undefined, digits = 0) =>
  v == null ? '—' : v.toLocaleString('vi-VN', {minimumFractionDigits: digits, maximumFractionDigits: digits});

export type Table = {head: string[]; rows: (string | number)[][]};
export type Series = {key: string; label: string; color: string; values: (number | null)[]};

/** Chart card: title, one-line takeaway, a chart/table switch, so every chart has an accessible table twin. */
export function Card({title, note, table, children, wide}: {title: string; note?: React.ReactNode; table?: Table; children: React.ReactNode; wide?: boolean}) {
  const [asTable, setAsTable] = useState(false);
  return <section className={'viz-card' + (wide ? ' wide' : '')}>
    <div className="viz-head"><div><h3>{title}</h3>{note && <p>{note}</p>}</div>
      {table && <div className="viz-switch" role="group" aria-label="Kiểu hiển thị">
        <button className={!asTable ? 'on' : ''} aria-pressed={!asTable} onClick={() => setAsTable(false)}>Biểu đồ</button>
        <button className={asTable ? 'on' : ''} aria-pressed={asTable} onClick={() => setAsTable(true)}>Bảng</button></div>}</div>
    {asTable && table ? <div className="viz-table-wrap"><table className="viz-table"><thead><tr>{table.head.map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table></div> : children}
  </section>;
}

export function Legend({items}: {items: {label: string; color: string}[]}) {
  return <ul className="viz-legend">{items.map(i => <li key={i.label}><i style={{background: i.color}}/>{i.label}</li>)}</ul>;
}

/** Headline number with an optional change versus the previous run (arrow + words, never colour alone). */
export function Tile({label, value, hint, delta, unit = 'điểm'}: {label: string; value: string; hint?: string; delta?: number | null; unit?: string}) {
  const shown = delta == null || Math.abs(delta) < 0.0005 ? null : delta;
  return <div className="viz-tile" title={hint}>
    <span className="viz-tile-label">{label}</span><strong>{value}</strong>
    <small className={shown == null ? '' : shown > 0 ? 'up' : 'down'}>
      {shown == null ? 'Không đổi / chưa có lần trước' : (shown > 0 ? '▲ tăng ' : '▼ giảm ') + (unit === 'điểm' ? (Math.abs(shown) * 100).toFixed(1).replace('.', ',') + ' điểm %' : num(Math.abs(shown), 2))}
    </small></div>;
}

/** Ratios 0..1 as a list of meters: the track is the whole, the fill the share. */
export function Meters({items}: {items: {label: string; value: number | null; hint?: string}[]}) {
  return <ul className="viz-meters">{items.map(i => <li key={i.label} title={i.hint}>
    <span>{i.label}</span>
    <div className="track" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={i.value == null ? undefined : Math.round(i.value * 100)} aria-label={i.label}>
      <div className="fill" style={{width: (i.value ?? 0) * 100 + '%'}}/></div>
    <b>{pct(i.value)}</b></li>)}</ul>;
}

/** Ranked horizontal bars for a distribution (entity types, relation types). */
export function RankedBars({items, color = SERIES.blue}: {items: {label: string; count: number}[]; color?: string}) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.max(1, ...items.map(i => i.count)), total = items.reduce((s, i) => s + i.count, 0) || 1;
  return <ul className="viz-bars">{items.map(i => <li key={i.label} onMouseEnter={() => setHover(i.label)} onMouseLeave={() => setHover(null)}>
    <span title={i.label}>{i.label}</span>
    <div className="track"><div className="fill" style={{width: (i.count / max) * 100 + '%', background: color, opacity: hover && hover !== i.label ? .45 : 1}}/></div>
    <b>{num(i.count)}</b>
    {hover === i.label && <em className="viz-tip" role="tooltip">{i.label}: {num(i.count)} ({pct(i.count / total)})</em>}</li>)}</ul>;
}

const W = 640, H = 260, L = 44, R = 16, T = 18, B = 34;
const plotW = W - L - R, plotH = H - T - B;
const yAt = (v: number, max: number) => T + plotH - (v / max) * plotH;
const ticks = (max: number) => max <= 1 ? [0, .25, .5, .75, 1] : Array.from({length: 5}, (_, i) => Math.round((max / 4) * i));

function Axes({max, percent, categories, xAt}: {max: number; percent: boolean; categories: string[]; xAt: (i: number) => number}) {
  return <g>
    {ticks(max).map(t => <g key={t}><line x1={L} x2={W - R} y1={yAt(t, max)} y2={yAt(t, max)} stroke={t === 0 ? AXIS : GRID}/>
      <text x={L - 8} y={yAt(t, max) + 4} textAnchor="end" fontSize="11" fill={INK2}>{percent ? Math.round(t * 100) + '%' : t}</text></g>)}
    {categories.map((c, i) => <text key={c + i} x={xAt(i)} y={H - 12} textAnchor="middle" fontSize="11" fill={INK2}><title>{c}</title>{c.length > 16 ? c.slice(0, 15) + '…' : c}</text>)}
  </g>;
}

// A bar with a 4px rounded data end and a flat base on the axis.
const barPath = (x: number, y: number, w: number, h: number) => {
  const r = Math.min(4, w / 2, h);
  return h <= 0 ? '' : `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
};

/** Grouped bars: one cluster per category, one bar per series (the ablation of retrieval sources). */
export function GroupedBars({categories, series, label}: {categories: string[]; series: Series[]; label: string}) {
  const [hover, setHover] = useState<{c: number; s: number} | null>(null);
  const cluster = plotW / categories.length, gap = 2, bar = Math.min(26, (cluster * .72 - gap * (series.length - 1)) / series.length);
  const groupW = bar * series.length + gap * (series.length - 1);
  const xAt = (c: number) => L + cluster * c + cluster / 2;
  return <div className="viz-svg">
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMinYMid meet" role="img" aria-label={label}>
      <Axes max={1} percent categories={categories} xAt={xAt}/>
      {categories.map((_, c) => {
        const best = Math.max(...series.map(s => s.values[c] ?? 0));
        return series.map((s, k) => {
          const v = s.values[c] ?? 0, x = xAt(c) - groupW / 2 + k * (bar + gap), h = (v / 1) * plotH;
          const faded = hover && !(hover.c === c && hover.s === k);
          return <g key={s.key + c} onMouseEnter={() => setHover({c, s: k})} onMouseLeave={() => setHover(null)}>
            <rect x={x - 1} y={T} width={bar + 2} height={plotH} fill="transparent"/>
            <path d={barPath(x, yAt(v, 1), bar, h)} fill={s.color} opacity={faded ? .45 : 1}/>
            {v > 0 && v === best && <text x={x + bar / 2} y={yAt(v, 1) - 5} textAnchor="middle" fontSize="11" fontWeight="600" fill={INK}>{Math.round(v * 100)}%</text>}
          </g>;
        });
      })}
    </svg>
    {hover && <div className="viz-tip floating" role="tooltip" style={{left: `${(xAt(hover.c) / W) * 100}%`}}>
      <b>{categories[hover.c]}</b>{series.map((s, k) => <div key={s.key} className={k === hover.s ? 'cur' : ''}><i style={{background: s.color}}/>{s.label}<span>{pct(s.values[hover.c])}</span></div>)}</div>}
  </div>;
}

/** Column chart for one series with few categories; every column carries its count. */
export function Columns({categories, values, color = SERIES.blue, label}: {categories: string[]; values: number[]; color?: string; label: string}) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...values), top = Math.ceil(max * 1.1), cluster = plotW / categories.length, bar = Math.min(34, cluster * .55);
  const xAt = (i: number) => L + cluster * i + cluster / 2;
  return <div className="viz-svg">
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMinYMid meet" role="img" aria-label={label}>
      <Axes max={top} percent={false} categories={categories} xAt={xAt}/>
      {values.map((v, i) => <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
        <rect x={xAt(i) - cluster / 2} y={T} width={cluster} height={plotH} fill="transparent"/>
        <path d={barPath(xAt(i) - bar / 2, yAt(v, top), bar, (v / top) * plotH)} fill={color} opacity={hover != null && hover !== i ? .45 : 1}/>
        <text x={xAt(i)} y={yAt(v, top) - 5} textAnchor="middle" fontSize="11" fontWeight="600" fill={INK}>{num(v)}</text></g>)}
    </svg>
    {hover != null && <div className="viz-tip floating" role="tooltip" style={{left: `${(xAt(hover) / W) * 100}%`}}><b>{categories[hover]} thực thể</b><div>{num(values[hover])} thành phần</div></div>}
  </div>;
}

/** Lines across runs: 2px strokes, 8px markers, a crosshair tooltip and a label on the last point. */
export function Lines({categories, series, label}: {categories: string[]; series: Series[]; label: string}) {
  const [hover, setHover] = useState<number | null>(null);
  const n = categories.length, xAt = (i: number) => n === 1 ? L + plotW / 2 : L + (plotW * i) / (n - 1);
  return <div className="viz-svg">
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMinYMid meet" role="img" aria-label={label}>
      <Axes max={1} percent categories={categories} xAt={xAt}/>
      {hover != null && <line x1={xAt(hover)} x2={xAt(hover)} y1={T} y2={T + plotH} stroke={AXIS} strokeDasharray="3 3"/>}
      {series.map(s => {
        const pts = s.values.map((v, i) => v == null ? null : [xAt(i), yAt(v, 1)] as [number, number]);
        const path = pts.reduce((d, p, i) => p ? d + (i && pts[i - 1] ? 'L' : 'M') + p[0] + ',' + p[1] : d, '');
        const last = pts.map((p, i) => p ? i : -1).filter(i => i >= 0).pop();
        return <g key={s.key}>
          <path d={path} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"/>
          {pts.map((p, i) => p && <circle key={i} cx={p[0]} cy={p[1]} r={hover === i ? 5 : 4} fill={s.color} stroke="#fff" strokeWidth="2"/>)}
          {last != null && pts[last] && <text x={Math.min(W - 4, pts[last]![0] + 9)} y={pts[last]![1] + 4} fontSize="11" fontWeight="600" fill={INK} textAnchor={n > 1 ? 'end' : 'start'} dy={n > 1 ? -10 : 0}>{s.label}</text>}
        </g>;
      })}
      {categories.map((_, i) => <rect key={i} x={xAt(i) - plotW / Math.max(n, 1) / 2} y={T} width={plotW / Math.max(n, 1)} height={plotH} fill="transparent"
        onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}/>)}
    </svg>
    {hover != null && <div className="viz-tip floating" role="tooltip" style={{left: `${(xAt(hover) / W) * 100}%`}}>
      <b>{categories[hover]}</b>{series.map(s => <div key={s.key}><i style={{background: s.color}}/>{s.label}<span>{pct(s.values[hover])}</span></div>)}</div>}
  </div>;
}
