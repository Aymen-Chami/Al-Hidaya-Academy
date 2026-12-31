// A compact table that sorts by any column with a `value`. On phones each row becomes a small
// block with the column names beside the values, and sorting moves to a dropdown.
//
//   columns: [{ key, label, value?: (row) => sortable, render: (row) => node, end?: true, brief?: true }]
//   brief: shown on phones before the row is opened; the rest appears when it is.
//   rowLabel(row): what the row is about, for screen readers.
//   pinned(row): rows that stay on top however the rest is sorted.
//   renderDetail(row): an extra full-width area under the row (a form, for example), or null.
import { Fragment, useState } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronsUpDown } from "lucide-react";
import { cx } from "../lib/cx";

const compare = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true }));

export default function DataTable({ label, columns, rows, rowKey = (r) => r.id, rowLabel, rowClass, renderDetail, initialSort, pinned }) {
  const [sort, setSort] = useState({ key: initialSort, up: true });
  const [expanded, setExpanded] = useState(() => new Set()); // phones only
  const expand = (key) =>
    setExpanded((s) => {
      const next = new Set(s);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  const sortable = columns.filter((c) => c.value);
  const by = sortable.find((c) => c.key === sort.key);
  const inOrder = by ? [...rows].sort((a, b) => compare(by.value(a), by.value(b)) * (sort.up ? 1 : -1)) : rows;
  const sorted = pinned ? [...inOrder.filter(pinned), ...inOrder.filter((r) => !pinned(r))] : inOrder;
  const toggle = (key) => setSort((s) => ({ key, up: s.key === key ? !s.up : true }));

  return (
    <div className="table-wrap">
      <label className="table-sort">
        Sort by
        <select className="input input--sm" value={sort.key} onChange={(e) => setSort({ key: e.target.value, up: true })}>
          {sortable.map((c) => (
            <option key={c.key} value={c.key}>
              {c.label}
            </option>
          ))}
        </select>
      </label>
      <table className="table" aria-label={label}>
        <thead>
          <tr>
            {columns.map((c) => {
              const active = sort.key === c.key;
              const Icon = !active ? ChevronsUpDown : sort.up ? ArrowUp : ArrowDown;
              return (
                <th key={c.key} scope="col" className={cx(c.end && "table__end")} aria-sort={active ? (sort.up ? "ascending" : "descending") : undefined}>
                  {c.value ? (
                    <button type="button" className={cx("table__sort", active && "is-active")} onClick={() => toggle(c.key)}>
                      {c.label}
                      <Icon size={14} aria-hidden="true" />
                    </button>
                  ) : (
                    <span className={cx(!c.label && "sr-only")}>{c.label || "Actions"}</span>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const detail = renderDetail?.(row);
            const key = rowKey(row);
            const open = expanded.has(key) || !!detail;
            return (
              <Fragment key={key}>
                <tr className={cx("table__row", open && "is-expanded", rowClass?.(row))}>
                  {columns.map((c) => {
                    const content = c.render(row);
                    // An empty cell shows a dash, or nothing on phones.
                    return (
                      <td key={c.key} data-label={c.label || undefined} className={cx(c.end && "table__end", !c.brief && "table__more")}>
                        {content || content === 0 ? <div>{content}</div> : null}
                      </td>
                    );
                  })}
                  <td className="table__expand">
                    <button type="button" className="icon-btn" aria-expanded={open} aria-label={`Details for ${rowLabel(row)}`} onClick={() => expand(key)}>
                      <ChevronDown size={18} aria-hidden="true" />
                    </button>
                  </td>
                </tr>
                {detail && (
                  <tr className="table__detail">
                    <td colSpan={columns.length}>{detail}</td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
