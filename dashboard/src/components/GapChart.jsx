import React, { useCallback, useEffect, useState } from 'react';

const W = 640, H = 352, M = { top: 28, right: 24, bottom: 44, left: 66 };
const PW = W - M.left - M.right, PH = H - M.top - M.bottom;
const LABELED = 5;
const pct = (v) => (v == null ? 'unknown' : `${Math.round(v * 100)}%`);

// Demand against saturation for topics active now. Upper left = act first.
export function GapChart({ authFetch }) {
  const [items, setItems] = useState(null);
  const [hover, setHover] = useState(null);

  const load = useCallback(async () => {
    const res = await authFetch('/gap');
    if (res?.ok) setItems((await res.json()).items ?? []);
  }, [authFetch]);

  useEffect(() => {
    load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [load]);

  if (items === null) return <p style={t.note}>Loading…</p>;
  if (items.length === 0) return <p style={t.note}>No topics are active right now.</p>;

  const plotted = items.filter((i) => i.saturation != null);
  const unknown = items.filter((i) => i.saturation == null);
  const x = (v) => M.left + v * PW;
  const y = (v) => M.top + (1 - v) * PH;

  // Label the strongest gaps, skipping any that would overlap an earlier label.
  const placed = [];
  plotted.slice(0, LABELED).forEach((i) => {
    const right = x(i.saturation) > W - 170;
    const lx = x(i.saturation) + (right ? -11 : 11);
    const width = Math.min(i.topic_cluster.length, 24) * 7;
    const [from, to] = right ? [lx - width, lx] : [lx, lx + width];
    const pos = { i, right, lx, ly: y(i.demand) + 4, from, to };
    if (!placed.some((p) => Math.abs(p.ly - pos.ly) < 15 && p.from < to && from < p.to)) placed.push(pos);
  });

  return (
    <div>
      {plotted.length > 0 && (
        <div style={{ position: 'relative' }}>
          <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
               aria-label="Demand against market saturation for topics active now">
            {[0, 0.5, 1].map((v) => (
              <g key={v}>
                <line x1={M.left} x2={W - M.right} y1={y(v)} y2={y(v)} stroke="var(--primary-10)" />
                <line y1={M.top} y2={H - M.bottom} x1={x(v)} x2={x(v)} stroke="var(--primary-10)" />
                <text x={M.left - 8} y={y(v) + 4} textAnchor="end" style={t.tick}>{pct(v)}</text>
                <text x={x(v)} y={H - M.bottom + 18} textAnchor="middle" style={t.tick}>{pct(v)}</text>
              </g>
            ))}
            <text x={x(0)} y={M.top - 12} style={{ ...t.tick, fontStyle: 'italic' }}>Top left: rising and not crowded yet</text>
            <text x={M.left + PW / 2} y={H - 6} textAnchor="middle" style={t.tick}>Market saturation (news coverage)</text>
            <text transform={`translate(12 ${M.top + PH / 2}) rotate(-90)`} textAnchor="middle" style={t.tick}>Demand (surge probability)</text>
            {plotted.map((i) => (
              <g key={i.topic_cluster} tabIndex={0}
                 aria-label={`${i.topic_cluster}: demand ${pct(i.demand)}, saturation ${pct(i.saturation)}`}
                 onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}
                 onFocus={() => setHover(i)} onBlur={() => setHover(null)} style={{ outline: 'none' }}>
                <circle cx={x(i.saturation)} cy={y(i.demand)} r="16" fill="transparent" />
                <circle cx={x(i.saturation)} cy={y(i.demand)} r={hover === i ? 8 : 6}
                        fill="var(--primary)" stroke="var(--white)" strokeWidth="2" />
              </g>
            ))}
            {placed.map(({ i, right, lx, ly }) => (
              <text key={i.topic_cluster} x={lx} y={ly} textAnchor={right ? 'end' : 'start'}
                    style={{ ...t.tick, fill: 'var(--dark)', pointerEvents: 'none' }}>
                {i.topic_cluster.length > 24 ? `${i.topic_cluster.slice(0, 23)}…` : i.topic_cluster}
              </text>
            ))}
          </svg>
          {hover && (
            <div role="status" style={{
              ...t.tip,
              left: `${(x(hover.saturation) / W) * 100}%`,
              top: `${(y(hover.demand) / H) * 100}%`,
              transform: `translate(${hover.saturation > 0.6 ? 'calc(-100% - 14px)' : '14px'}, ${hover.demand < 0.4 ? '-100%' : '0'})`,
            }}>
              <strong>{hover.topic_cluster}</strong>
              <div>Gap {pct(hover.gap)}</div>
              <div>Demand {pct(hover.demand)}</div>
              <div>Saturation {pct(hover.saturation)}</div>
              <div>Relevance {pct(hover.relevance)}</div>
            </div>
          )}
        </div>
      )}
      {unknown.length > 0 && (
        <p style={t.note}>
          Saturation unknown, so not plotted: {unknown.map((i) => `${i.topic_cluster} (demand ${pct(i.demand)})`).join(', ')}.
        </p>
      )}
      {items.every((i) => i.relevance == null) && (
        <p style={t.note}>Relevance is not included until your product is described in config/company_profile.json.</p>
      )}
      <details style={{ marginTop: '10px' }}>
        <summary style={{ ...t.note, cursor: 'pointer' }}>Show as table</summary>
        <table style={t.table}>
          <thead><tr>{['Topic', 'Gap', 'Demand', 'Saturation', 'Relevance'].map((h) => <th key={h} style={t.th}>{h}</th>)}</tr></thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.topic_cluster}>
                <td style={t.td}>{i.topic_cluster}</td>
                {[i.gap, i.demand, i.saturation, i.relevance].map((v, n) => <td key={n} style={t.td}>{pct(v)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

const text = { fontFamily: 'var(--fb)', color: 'var(--mid)' };
const t = {
  tick: { ...text, fontSize: '12px', fill: 'var(--mid)' },
  note: { ...text, fontSize: '12px', lineHeight: 1.6, margin: '8px 0 0' },
  tip: {
    position: 'absolute', pointerEvents: 'none', whiteSpace: 'nowrap', zIndex: 2,
    backgroundColor: 'var(--white)', color: 'var(--dark)', border: '1px solid var(--primary-30)',
    borderRadius: '8px', padding: '8px 12px', fontFamily: 'var(--fb)', fontSize: '12px', lineHeight: 1.6,
  },
  table: { width: '100%', borderCollapse: 'collapse', marginTop: '8px', fontFamily: 'var(--fb)', fontSize: '12px' },
  th: { textAlign: 'left', color: 'var(--mid)', fontWeight: 500, padding: '6px 8px', borderBottom: '1px solid var(--primary-30)' },
  td: { padding: '6px 8px', borderBottom: '1px solid var(--primary-10)', fontVariantNumeric: 'tabular-nums' },
};
