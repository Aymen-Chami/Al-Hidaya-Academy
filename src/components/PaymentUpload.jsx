// Principal only: record many payments at once from an Excel list. The server works out what each row
// would do without saving, that's shown here, and the same file is sent again to save it.
import { useState } from "react";
import { CircleCheck, Download, TriangleAlert } from "lucide-react";
import { tuitionApi } from "../api/endpoints";
import DataTable from "./DataTable";
import { ActionButton, Field, Pill } from "./ui";
import { cx } from "../lib/cx";
import { useAction } from "../lib/hooks";
import { PAYMENT_METHODS, formatDay, plural, toDay, usd } from "../lib/domain";

const STATUS = {
  problem: { label: "Can't use", tone: "danger" },
  recorded: { label: "To record", tone: "success" },
  already: { label: "Already recorded", tone: "neutral" },
  unpaid: { label: "Not paid", tone: "warning" },
};
const ORDER = Object.keys(STATUS);
const ACCOUNT = { created: "A parent account will be made", linked: "Will be connected to this parent" };
const DONE = { created: "Parent account made", linked: "Connected to this parent" };

export default function PaymentUpload({ notify, onDone }) {
  const [month, setMonth] = useState(() => toDay(new Date()).slice(0, 7));
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const { run, busy } = useAction(notify);
  const day = `${month}-01`;

  const look = async (chosen, forDay = day) => {
    setResult(null);
    setFile(chosen);
    if (chosen) setResult((await run("read", () => tuitionApi.importPayments(chosen, forDay, false))) ?? null);
  };
  const save = async () => {
    const r = await run("save", () => tuitionApi.importPayments(file, day, true), { success: "Saved." });
    if (r) {
      setResult(r);
      setFile(null);
      window.scrollTo({ top: 0 });
    }
  };
  const count = (status) => result.rows.filter((r) => r.status === status).length;
  const changes = result ? result.rows.filter((r) => r.plan || r.account).length : 0;

  return (
    <>
      <section className="panel section-gap" aria-labelledby="upload-title">
        <h2 id="upload-title" className="panel__title">
          Upload payments from Excel
        </h2>
        <p className="panel__subtitle">One row per child: the student, both parents, monthly or quarterly, whether they paid, how, and how much. You'll see what each row does before anything is saved.</p>
        <div className="upload-steps section-gap--sm">
          <Field label="Payments for" hint="Used for rows that don't name a month.">
            <input
              className="input"
              type="month"
              value={month}
              onChange={(e) => {
                if (!e.target.value) return;
                setMonth(e.target.value);
                if (file) look(file, `${e.target.value}-01`);
              }}
            />
          </Field>
          <Field label="Your list (.xlsx)" hint="Download the list first if you don't have one. Your students are already in it.">
            <input className="input input--file" type="file" accept=".xlsx" disabled={Boolean(busy)} onChange={(e) => (look(e.target.files[0] ?? null), (e.target.value = ""))} />
          </Field>
          <ActionButton className="btn btn--ghost" busy={busy === "download"} onClick={() => run("download", () => tuitionApi.paymentList(day), { success: "The list was downloaded." })}>
            <Download size={16} aria-hidden="true" />
            Download the list
          </ActionButton>
        </div>
        {busy === "read" && (
          <p className="muted" role="status">
            Reading {file?.name}…
          </p>
        )}
      </section>

      {result && (
        <section className="panel" aria-labelledby="rows-title">
          <h2 id="rows-title" className="panel__title">
            {result.saved ? (
              <>
                <CircleCheck size={18} aria-hidden="true" /> {plural(result.recorded, "payment")} recorded, {usd(result.recorded_cents)}
              </>
            ) : (
              "Check before saving"
            )}
          </h2>
          <p className="panel__subtitle">
            {[
              !result.saved && `${plural(count("recorded"), "payment")} to record (${usd(result.recorded_cents)})`,
              count("already") > 0 && `${count("already")} already recorded`,
              count("unpaid") > 0 && `${count("unpaid")} not paid`,
              count("problem") > 0 && `${plural(count("problem"), "row")} that can't be used`,
            ]
              .filter(Boolean)
              .join(", ")}
          </p>
          {count("problem") > 0 && (
            <p className="notice">
              <TriangleAlert size={18} aria-hidden="true" />
              <span>{result.saved ? "These rows weren't saved. Fix them in Excel and upload the list again. Payments already recorded won't be added twice." : "You can fix these rows in Excel and choose the file again, or save the others now."}</span>
            </p>
          )}
          <DataTable label="Rows in the list" columns={columnsFor(result.saved)} rows={result.rows} rowKey={(r) => r.row} rowLabel={(r) => r.student} initialSort="status" renderDetail={(r) => r.detail && <p className={cx("upload-note", r.status === "problem" && "upload-note--problem")}>{r.detail}</p>} />
          <div className="panel__footer">
            {result.saved ? (
              <button type="button" className="btn btn--primary" onClick={onDone}>
                See who paid
              </button>
            ) : (
              <>
                <ActionButton className="btn btn--primary" busy={busy === "save"} disabled={result.recorded === 0 && changes === 0 && count("unpaid") === 0} onClick={save}>
                  {result.recorded > 0 ? `Record ${plural(result.recorded, "payment")}` : "Save"}
                </ActionButton>
                <button type="button" className="btn btn--ghost" onClick={() => (setResult(null), setFile(null))}>
                  Cancel
                </button>
              </>
            )}
          </div>
        </section>
      )}
    </>
  );
}

const columnsFor = (saved) => [
  {
    key: "student",
    label: "Student",
    brief: true,
    value: (r) => r.student,
    render: (r) => (
      <>
        <strong>{r.student}</strong>
        <span className="table__sub">Row {r.row}</span>
      </>
    ),
  },
  {
    key: "status",
    label: "Result",
    brief: true,
    value: (r) => ORDER.indexOf(r.status) * 10000 + r.row,
    render: (r) => <Pill tone={STATUS[r.status].tone}>{saved && r.status === "recorded" ? "Recorded" : STATUS[r.status].label}</Pill>,
  },
  {
    key: "parent",
    label: "Family",
    value: (r) => r.parent,
    render: (r) =>
      r.parent && (
        <>
          {r.parent}
          {r.account && <span className="table__sub">{(saved ? DONE : ACCOUNT)[r.account]}</span>}
          {r.plan && (
            <span className="table__sub">
              {saved ? "Now" : "Will be"} {r.plan}
            </span>
          )}
        </>
      ),
  },
  { key: "for", label: "For", value: (r) => r.label ?? "", render: (r) => r.label },
  {
    key: "amount",
    label: "Amount",
    brief: true,
    value: (r) => r.amount_cents ?? 0,
    render: (r) =>
      r.amount_cents > 0 && (
        <>
          {usd(r.amount_cents)}
          <span className="table__sub">
            {PAYMENT_METHODS[r.method]}, {formatDay(r.paid_on)}
          </span>
        </>
      ),
  },
];
