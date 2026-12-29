// A compact table that sorts by any column with a `value`. On phones each row becomes a small
// block with the column names beside the values, and sorting moves to a dropdown.
//
//   columns: [{ key, label, value?: (row) => sortable, render: (row) => node, end?: true }]
//   renderDetail(row): an extra full-width area under the row (a form, for example), or null.
import { Fragment, useState } from "react";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { cx } from "../lib/cx";

const compare = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true }));

export default function DataTable({ label, columns, rows, rowKey = (r) => r.id, rowClass, renderDetail, initialSort }) {
  const [sort, setSort] = useState({ key: initialSort, up: true });
  const sortable = columns.filter((c) => c.value);
  const by = sortable.find((c) => c.key === sort.key);
  const sorted = by ? [...rows].sort((a, b) => compare(by.value(a), by.value(b)) * (sort.up ? 1 : -1)) : rows;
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
            return (
              <Fragment key={rowKey(row)}>
                <tr className={cx("table__row", detail && "has-detail", rowClass?.(row))}>
                  {columns.map((c) => {
                    const content = c.render(row);
                    // An empty cell shows a dash, or nothing on phones.
                    return (
                      <td key={c.key} data-label={c.label || undefined} className={cx(c.end && "table__end")}>
                        {content || content === 0 ? <div>{content}</div> : null}
                      </td>
                    );
                  })}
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
