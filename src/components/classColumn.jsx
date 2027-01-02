// The first column of every report about classes.
import { periodLabel } from "../lib/domain";

export const classColumn = {
  key: "name",
  label: "Class",
  brief: true,
  value: (r) => r.name,
  render: (r) => (
    <>
      <strong>{r.name}</strong>
      <span className="table__sub">{[periodLabel(r.period), r.teacher].filter(Boolean).join(", ")}</span>
    </>
  ),
};
