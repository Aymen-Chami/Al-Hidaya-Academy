// Principal only: which teachers enter hours, their hours for a month, and what each is paid for it.
// Each teacher sees only their own.
import { useCallback, useState } from "react";
import { Clock } from "lucide-react";
import { timesheetApi } from "../api/endpoints";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, formatMinutes, parseUsd, toDay, usd } from "../lib/domain";

export default function TimesheetsView({ notify, onChanged }) {
  const [month, setMonth] = useState(() => toDay(new Date()).slice(0, 7));
  const fetcher = useCallback(() => timesheetApi.month(`${month}-01`), [month]);
  const list = useResource(fetcher, { interval: 30000 });
  const { run, busy } = useAction(notify);
  const reload = () => {
    list.reload();
    onChanged();
  };
  const all = list.data ?? [];
  const shown = all.filter((t) => t.enabled || t.minutes > 0 || t.pay);
  const off = all.filter((t) => !shown.includes(t));
  return (
    <div className="page">
      <PageHeader eyebrow="School" icon={Clock} title="Teacher hours" description="Private between you and each teacher. Managers and other teachers can't see it." />
      <div className="attendance-toolbar">
        <Field label="Month">
          <input className="input" type="month" value={month} max={toDay(new Date()).slice(0, 7)} onChange={(e) => e.target.value && setMonth(e.target.value)} />
        </Field>
      </div>
      {list.loading ? (
        <LoadingState label="Loading hours…" />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : (
        <div className="stack">
          {shown.map((t) => (
            <Teacher key={`${t.teacher_id}-${month}`} teacher={t} run={run} busy={busy} reload={reload} />
          ))}
          {all.length === 0 && (
            <EmptyState icon={Clock} title="No teachers yet">
              Add a teacher under People and accounts first.
            </EmptyState>
          )}
          {off.length > 0 && (
            <section className="panel" aria-labelledby="off-title">
              <h2 id="off-title" className="panel__title">
                Not using hours
              </h2>
              <p className="muted">Turn it on, and the teacher gets a “My hours” page.</p>
              <ul className="rows">
                {off.map((t) => (
                  <li key={t.teacher_id} className="rows__item">
                    <span className="rows__main rows__title">{t.name}</span>
                    <ActionButton
                      className="btn btn--ghost btn--sm"
                      busy={busy === `on-${t.teacher_id}`}
                      aria-label={`Turn on hours for ${t.name}`}
                      onClick={() => run(`on-${t.teacher_id}`, () => timesheetApi.setAccess(t.teacher_id, true), { success: `${t.name} can enter hours now.`, after: reload })}
                    >
                      Turn on
                    </ActionButton>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

function Teacher({ teacher: t, run, busy, reload }) {
  const [mode, setMode] = useState(null); // "pay" | "remove"
  const key = `pay-${t.teacher_id}`;
  const hourly = t.pay?.minutes > 0 ? (t.pay.amount_cents * 60) / t.pay.minutes : null;
  return (
    <section className="panel" aria-label={t.name}>
      <div className="report__bar">
        <h2 className="panel__title">{t.name}</h2>
        <strong>{formatMinutes(t.minutes)}</strong>
        {!t.enabled && <Pill>Turned off</Pill>}
      </div>
      {t.entries.length === 0 ? (
        <p className="muted">No hours entered for this month.</p>
      ) : (
        <ul className="rows">
          {t.entries.map((e) => (
            <li key={e.id} className="rows__item">
              <div className="rows__main">
                <p>{formatDay(e.day, { weekday: "short", month: "short", day: "numeric" })}</p>
                {e.note && <p className="muted">{e.note}</p>}
              </div>
              <span>{formatMinutes(e.minutes)}</span>
            </li>
          ))}
        </ul>
      )}
      {t.pay && mode !== "pay" && (
        <div className="pay">
          <p className="pay__amount">
            {usd(t.pay.amount_cents)} <Pill tone={t.pay.paid_on ? "success" : "info"}>{t.pay.paid_on ? `Paid ${formatDay(t.pay.paid_on)}` : "Not paid yet"}</Pill>
          </p>
          {t.pay.note && <p className="prewrap">{t.pay.note}</p>}
          <p className="muted">
            For {formatMinutes(t.pay.minutes)}
            {hourly !== null && `, ${usd(hourly)} an hour`}. {t.name} can see this, and can't change the hours while it's here.
          </p>
        </div>
      )}
      {mode === "pay" ? (
        <PayForm
          teacher={t}
          busy={busy === key}
          onCancel={() => setMode(null)}
          onSubmit={async (fields) => {
            const ok = await run(key, async () => (await timesheetApi.setPay(t.teacher_id, t.month, fields), true), { success: `Saved. ${t.name} can see it.`, after: reload });
            if (ok) setMode(null);
          }}
        />
      ) : (
        <div className="inline-form">
          <button type="button" className={t.pay ? "btn btn--ghost btn--sm" : "btn btn--primary btn--sm"} onClick={() => setMode("pay")} aria-label={`${t.pay ? "Change" : "Enter"} payment for ${t.name}`}>
            {t.pay ? "Change payment" : "Enter payment"}
          </button>
          {t.pay && (
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setMode("remove")}>
              Reopen hours
            </button>
          )}
          <ActionButton className="btn btn--link" busy={busy === `access-${t.teacher_id}`} onClick={() => run(`access-${t.teacher_id}`, () => timesheetApi.setAccess(t.teacher_id, !t.enabled), { success: t.enabled ? "Turned off. Their past hours are kept." : "Turned on.", after: reload })}>
            {t.enabled ? "Turn off hours" : "Turn on hours"}
          </ActionButton>
        </div>
      )}
      {mode === "remove" && (
        <ConfirmStrip
          title="Remove this payment and reopen the month?"
          body={`${t.name} will be able to change the hours, and won't see the ${usd(t.pay.amount_cents)} any more.`}
          confirmLabel="Remove and reopen"
          busy={busy === key}
          onCancel={() => setMode(null)}
          onConfirm={async () => {
            const ok = await run(key, async () => (await timesheetApi.removePay(t.teacher_id, t.month), true), { success: "The month is open again.", after: reload });
            if (ok) setMode(null);
          }}
        />
      )}
    </section>
  );
}

function PayForm({ teacher: t, busy, onSubmit, onCancel }) {
  const [amount, setAmount] = useState(t.pay ? (t.pay.amount_cents / 100).toFixed(2) : "");
  const [paidOn, setPaidOn] = useState(t.pay?.paid_on ?? "");
  const [note, setNote] = useState(t.pay?.note ?? "");
  const cents = parseUsd(amount);
  return (
    <form className="form-row section-gap--sm" onSubmit={(e) => (e.preventDefault(), onSubmit({ minutes: t.minutes, amount_cents: cents, paid_on: paidOn || null, note: note.trim() }))}>
      <Field label="Payment for the month ($)" hint={cents && t.minutes > 0 ? `${usd((cents * 60) / t.minutes)} an hour for ${formatMinutes(t.minutes)}` : `For ${formatMinutes(t.minutes)}`}>
        <input className="input" inputMode="decimal" required autoFocus placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value)} />
      </Field>
      <Field label="Paid on" optional hint="Leave empty until you've paid it.">
        <input className="input" type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
      </Field>
      <Field label="Note to the teacher" optional>
        <input className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={cents === null}>
          Save
        </ActionButton>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
