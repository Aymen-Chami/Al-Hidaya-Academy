// Small charts for the staff Home page, in plain HTML. Each value is also in a table under the
// chart, and shows in a tooltip on hover or keyboard focus.
import { useState } from "react";
import { cx } from "../lib/cx";

// columns: [{ key, label, tip: [[value, name, swatch?]], parts: [{ size, tone }], cap? }]
// `size` is 0..max; parts stack from the baseline up. `ticks` are the axis values, top one = max.
export function ColumnChart({ label, columns, ticks, formatTick }) {
  const [active, setActive] = useState(null);
  const max = ticks.at(-1);
  const every = columns.length > 6 ? 2 : 1; // too many dates to print them all
  return (
    <div className="columns" role="group" aria-label={label}>
      <div className="columns__plot">
        {ticks.map((t) => (
          <span key={t} className="columns__grid" style={{ bottom: `${(100 * t) / max}%` }} aria-hidden="true">
            <span>{formatTick(t)}</span>
          </span>
        ))}
        <div className="columns__bars">
          {columns.map((c, i) => (
            <div
              key={c.key}
              className={cx("columns__slot", active === c.key && "is-active")}
              tabIndex={0}
              role="img"
              aria-label={`${c.label}: ${c.tip.map(([value, name]) => `${value} ${name}`).join(", ")}`}
              onPointerEnter={() => setActive(c.key)}
              onPointerLeave={() => setActive(null)}
              onFocus={() => setActive(c.key)}
              onBlur={() => setActive(null)}
            >
              <span className="columns__stack">
                {c.cap && <span className="columns__cap">{c.cap}</span>}
                {[...c.parts].reverse().map((p) => p.size > 0 && <i key={p.tone} className={`tone-${p.tone}`} style={{ height: `${(100 * p.size) / max}%` }} />)}
              </span>
              {active === c.key && (
                <span className={cx("chart-tip", i > columns.length / 2 && "chart-tip--left")} aria-hidden="true">
                  <span className="chart-tip__title">{c.label}</span>
                  {c.tip.map(([value, name, tone]) => (
                    <span key={name} className="chart-tip__row">
                      {tone && <i className={`tone-${tone}`} />}
                      <strong>{value}</strong> {name}
                    </span>
                  ))}
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="columns__labels" aria-hidden="true">
        {columns.map((c, i) => (
          <span key={c.key}>{(columns.length - 1 - i) % every === 0 ? c.label : ""}</span>
        ))}
      </div>
    </div>
  );
}

// rows: [{ key, label, sub, value, max, tip }]. One bar per row, with the value at the end.
export function BarList({ label, rows }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="barlist" aria-label={label}>
      {rows.map((r) => (
        <li key={r.key} title={r.tip}>
          <span className="barlist__label">
            {r.label}
            <span className="table__sub">{r.sub}</span>
          </span>
          <span className="barlist__track" aria-hidden="true">
            <i style={{ width: `${(100 * r.value) / max}%` }} />
          </span>
          <span className="barlist__value">{r.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function Legend({ items }) {
  return (
    <p className="legend">
      {items.map(([name, tone]) => (
        <span key={name}>
          <i className={`tone-${tone}`} aria-hidden="true" />
          {name}
        </span>
      ))}
    </p>
  );
}

export function ChartNumbers({ head, rows }) {
  return (
    <details className="numbers">
      <summary>See the numbers</summary>
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([first, ...rest]) => (
            <tr key={first}>
              <th scope="row">{first}</th>
              {rest.map((v, i) => (
                <td key={head[i + 1]}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
