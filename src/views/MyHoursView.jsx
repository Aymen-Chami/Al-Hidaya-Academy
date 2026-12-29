// A teacher's own hours, and what the Principal pays for each month. Nobody else sees this page's
// numbers except the Principal. Once a payment is entered, that month's hours are closed.
import { useState } from "react";
import { Clock, Pencil, Trash2 } from "lucide-react";
import { timesheetApi } from "../api/endpoints";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, formatMinutes, lastSunday, parseHours, toDay, usd } from "../lib/domain";

export default function MyHoursView({ notify }) {
  const mine = useResource(timesheetApi.mine, { interval: 60000 });
  const { run, busy } = useAction(notify);
  if (mine.loading) return <LoadingState label="Loading your hours…" />;
  if (!mine.data) return <ErrorState error={mine.error} onRetry={mine.reload} />;
  const { enabled, months } = mine.data;
  return (
    <div className="page">
      <PageHeader eyebrow="Teacher" icon={Clock} title="My hours" description="Only you and the Principal can see this." />
      {enabled ? (
        <section className="panel section-gap" aria-label="Add hours">
          <EntryForm busy={busy === "add"} onSubmit={(fields) => run("add", () => timesheetApi.add(fields), { success: "Hours added.", after: mine.reload })} />
        </section>
      ) : (
        <p className="notice">
          <span>Entering hours is turned off for your account. {months.length > 0 ? "You can still read what's here." : "Ask the Principal if you need it."}</span>
        </p>
      )}
      {months.length === 0 && enabled && (
        <EmptyState icon={Clock} title="No hours yet">
          Add your first day above.
        </EmptyState>
      )}
      <div className="stack">
        {months.map((m) => (
          <Month key={m.month} month={m} canEdit={enabled && !m.pay} run={run} busy={busy} reload={mine.reload} />
        ))}
      </div>
    </div>
  );
}

function Month({ month: m, canEdit, run, busy, reload }) {
  const [editing, setEditing] = useState(null);
  return (
    <section className="panel" aria-label={formatDay(m.month, { month: "long", year: "numeric" })}>
      <div className="report__bar">
        <h2 className="panel__title">{formatDay(m.month, { month: "long", year: "numeric" })}</h2>
        <strong>{formatMinutes(m.minutes)}</strong>
      </div>
      {m.pay ? (
        <div className="pay">
          <p className="pay__amount">
            {usd(m.pay.amount_cents)} <Pill tone={m.pay.paid_on ? "success" : "info"}>{m.pay.paid_on ? `Paid ${formatDay(m.pay.paid_on)}` : "Approved, not paid yet"}</Pill>
          </p>
          {m.pay.note && <p className="prewrap">{m.pay.note}</p>}
          <p className="muted">For {formatMinutes(m.pay.minutes)}. This month is closed; message the Principal if something is wrong.</p>
        </div>
      ) : (
        <p className="muted">The Principal hasn't entered a payment for this month yet.</p>
      )}
      <ul className="rows">
        {m.entries.map((e) => (
          <li key={e.id} className="rows__item rows__item--wrap">
            {editing === e.id ? (
              <EntryForm
                saved={e}
                busy={busy === `save-${e.id}`}
                onCancel={() => setEditing(null)}
                onSubmit={async (fields) => {
                  if (await run(`save-${e.id}`, async () => (await timesheetApi.edit(e.id, fields), true), { success: "Saved.", after: reload })) setEditing(null);
                }}
              />
            ) : (
              <>
                <div className="rows__main">
                  <p className="rows__title">{formatDay(e.day, { weekday: "short", month: "short", day: "numeric" })}</p>
                  {e.note && <p className="muted">{e.note}</p>}
                </div>
                <span>{formatMinutes(e.minutes)}</span>
                {canEdit && (
                  <span className="announcement__tools">
                    <button type="button" className="icon-btn" aria-label={`Change ${formatDay(e.day)}`} onClick={() => setEditing(e.id)}>
                      <Pencil size={16} aria-hidden="true" />
                    </button>
                    <ActionButton className="icon-btn icon-btn--danger" busy={busy === `remove-${e.id}`} aria-label={`Remove ${formatDay(e.day)}`} onClick={() => run(`remove-${e.id}`, () => timesheetApi.remove(e.id), { success: "Removed.", after: reload })}>
                      <Trash2 size={16} aria-hidden="true" />
                    </ActionButton>
                  </span>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function EntryForm({ saved, busy, onSubmit, onCancel }) {
  const [day, setDay] = useState(saved?.day ?? lastSunday());
  const [hours, setHours] = useState(saved ? String(Math.round((saved.minutes / 60) * 100) / 100) : "");
  const [note, setNote] = useState(saved?.note ?? "");
  const minutes = parseHours(hours);
  return (
    <form
      className="inline-form inline-form--fields"
      onSubmit={async (e) => {
        e.preventDefault();
        const ok = await onSubmit({ day, minutes, note: note.trim() });
        if (ok && !saved) {
          setHours("");
          setNote("");
        }
      }}
    >
      <Field label="Day">
        <input className="input" type="date" required value={day} max={toDay(new Date())} onChange={(e) => setDay(e.target.value)} />
      </Field>
      <Field label="Hours">
        <input className="input" inputMode="decimal" required placeholder="2.5 or 2:30" value={hours} aria-invalid={hours !== "" && !minutes} onChange={(e) => setHours(e.target.value)} />
      </Field>
      <Field label="Note" optional>
        <input className="input" maxLength={200} placeholder="Teaching, preparation…" value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!minutes}>
        {saved ? "Save" : "Add"}
      </ActionButton>
      {onCancel && (
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      )}
    </form>
  );
}
