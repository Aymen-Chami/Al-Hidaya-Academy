// The school calendar. Anyone can read it and add it to their phone; Management and the Principal
// keep the dates. Sundays with class come from the first and last day, minus "No class" dates.
import { useState } from "react";
import { CalendarDays, Download, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { calendarApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, formatDays, toDay } from "../lib/domain";

const KINDS = { no_class: { label: "No class", tone: "danger" }, exam: { label: "Exam", tone: "warning" }, event: { label: "Event", tone: "info" } };
const month = (day) => formatDay(`${day.slice(0, 7)}-01`, { month: "long", year: "numeric" });

export default function CalendarView({ notify }) {
  const { user } = useAuth();
  const admin = isAdmin(user);
  const cal = useResource(calendarApi.get, { interval: 60000 });
  const [adding, setAdding] = useState(false);
  const [past, setPast] = useState(false);
  const { run, busy } = useAction(notify);
  if (cal.loading) return <LoadingState label="Loading the calendar…" />;
  if (!cal.data) return <ErrorState error={cal.error} onRetry={cal.reload} />;

  const today = toDay(new Date());
  const all = [
    ...cal.data.class_days.map((d) => ({ key: `class-${d}`, first_day: d, last_day: d, title: "Sunday School" })),
    ...cal.data.events.map((e) => ({ ...e, key: `event-${e.id}` })),
  ].sort((a, b) => a.first_day.localeCompare(b.first_day));
  const shown = past ? all : all.filter((e) => e.last_day >= today);
  const months = [...new Set(shown.map((e) => month(e.first_day)))];

  return (
    <div className="page">
      <PageHeader
        eyebrow="School"
        icon={CalendarDays}
        title="Calendar"
        description="Class days, holidays, exams and events."
        actions={
          admin && (
            <button type="button" className={cx("btn", adding ? "btn--ghost" : "btn--primary")} aria-expanded={adding} onClick={() => setAdding((a) => !a)}>
              {!adding && <Plus size={16} aria-hidden="true" />}
              {adding ? "Close" : "Add a date"}
            </button>
          )
        }
      />
      {admin && adding && (
        <EventForm
          busy={busy === "add"}
          onSubmit={async (fields) => {
            if (await run("add", () => calendarApi.add(fields), { success: "Added.", after: cal.reload })) setAdding(false);
          }}
        />
      )}
      {admin && <SchoolDates saved={cal.data} busy={busy === "dates"} onSave={(fields) => run("dates", () => calendarApi.saveDates(fields), { success: "Saved.", after: cal.reload })} />}

      {all.length === 0 ? (
        <EmptyState icon={CalendarDays} title="No dates yet">
          {admin ? "Set the first and last day of school, then add holidays, exams and events." : "The school hasn't added its dates yet."}
        </EmptyState>
      ) : (
        <>
          <div className="calendar-tools">
            <ActionButton className="btn btn--ghost btn--sm" busy={busy === "file"} onClick={() => run("file", calendarApi.download, { success: "Open the downloaded file to add the dates." })}>
              <Download size={15} aria-hidden="true" />
              Add to my calendar
            </ActionButton>
            <a className="btn btn--ghost btn--sm" href={`webcal://${window.location.host}${calendarApi.feedPath}`}>
              <RefreshCw size={15} aria-hidden="true" />
              Subscribe on iPhone or Mac
            </a>
            {all.some((e) => e.last_day < today) && (
              <button type="button" className="btn btn--link" onClick={() => setPast((p) => !p)}>
                {past ? "Hide past dates" : "Show past dates"}
              </button>
            )}
          </div>
          <p className="muted">Subscribing keeps up with changes. A downloaded file doesn't.</p>
          {months.map((m) => (
            <section key={m} className="panel calendar-month" aria-label={m}>
              <h2 className="panel__title">{m}</h2>
              <ul className="rows">
                {shown
                  .filter((e) => month(e.first_day) === m)
                  .map((e) => (
                    <CalendarRow key={e.key} entry={e} admin={admin} run={run} busy={busy} reload={cal.reload} />
                  ))}
              </ul>
            </section>
          ))}
          {shown.length === 0 && <p className="muted">Nothing more this year.</p>}
        </>
      )}
    </div>
  );
}

function CalendarRow({ entry: e, admin, run, busy, reload }) {
  const [mode, setMode] = useState(null); // "edit" | "remove"
  if (mode === "edit") {
    return (
      <li className="rows__item rows__item--wrap">
        <div className="rows__form">
          <EventForm
            saved={e}
            busy={busy === e.key}
            onCancel={() => setMode(null)}
            onSubmit={async (fields) => {
              if (await run(e.key, async () => (await calendarApi.edit(e.id, fields), true), { success: "Saved.", after: reload })) setMode(null);
            }}
          />
        </div>
      </li>
    );
  }
  return (
    <li className="rows__item rows__item--wrap">
      <span className="calendar-day">{formatDays(e)}</span>
      <div className="rows__main">
        <p className={cx(e.kind && "rows__title")}>{e.title}</p>
        {e.details && <p className="muted prewrap">{e.details}</p>}
      </div>
      {e.kind && <Pill tone={KINDS[e.kind].tone}>{KINDS[e.kind].label}</Pill>}
      {admin && e.kind && (
        <span className="announcement__tools">
          <button type="button" className="icon-btn" aria-label={`Edit ${e.title}`} onClick={() => setMode("edit")}>
            <Pencil size={16} aria-hidden="true" />
          </button>
          <button type="button" className="icon-btn icon-btn--danger" aria-label={`Remove ${e.title}`} onClick={() => setMode("remove")}>
            <Trash2 size={16} aria-hidden="true" />
          </button>
        </span>
      )}
      {mode === "remove" && (
        <div className="rows__form">
          <ConfirmStrip
            title={`Remove ${e.title}?`}
            body={e.kind === "no_class" ? "Class days return to these dates." : "It disappears from the calendar for everyone."}
            confirmLabel="Remove"
            busy={busy === e.key}
            onCancel={() => setMode(null)}
            onConfirm={() => run(e.key, () => calendarApi.remove(e.id), { success: "Removed.", after: reload })}
          />
        </div>
      )}
    </li>
  );
}

function EventForm({ saved, busy, onSubmit, onCancel }) {
  const [f, setF] = useState(() => ({
    kind: saved?.kind ?? "no_class",
    title: saved?.title ?? "",
    first_day: saved?.first_day ?? "",
    last_day: saved && saved.last_day !== saved.first_day ? saved.last_day : "",
    details: saved?.details ?? "",
  }));
  const bind = (key) => ({ value: f[key], onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  return (
    <form className={cx("stack", !saved && "panel section-gap")} onSubmit={(e) => (e.preventDefault(), onSubmit({ ...f, title: f.title.trim(), last_day: f.last_day || f.first_day }))}>
      <div className="form-grid form-grid--even">
        <Field label="Type">
          <select className="input" {...bind("kind")}>
            {Object.entries(KINDS).map(([value, k]) => (
              <option key={value} value={value}>
                {k.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Title">
          <input className="input" required maxLength={120} placeholder="Winter break" {...bind("title")} />
        </Field>
        <Field label="Date">
          <input className="input" type="date" required {...bind("first_day")} />
        </Field>
        <Field label="Last day" optional>
          <input className="input" type="date" min={f.first_day} {...bind("last_day")} />
        </Field>
      </div>
      <Field label="Details" optional hint="Anyone can read the calendar, without logging in.">
        <textarea className="input" rows={2} maxLength={1000} {...bind("details")} />
      </Field>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!f.title.trim() || !f.first_day}>
          {saved ? "Save" : "Add"}
        </ActionButton>
        {onCancel && (
          <button type="button" className="btn btn--ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

function SchoolDates({ saved, busy, onSave }) {
  const [first, setFirst] = useState(saved.first_day ?? "");
  const [last, setLast] = useState(saved.last_day ?? "");
  const changed = first !== (saved.first_day ?? "") || last !== (saved.last_day ?? "");
  return (
    <form className="panel section-gap" onSubmit={(e) => (e.preventDefault(), onSave({ first_day: first || null, last_day: last || null }))}>
      <h2 className="panel__title">School year</h2>
      <p className="muted">Every Sunday between these dates is a class day, except the “No class” dates you add.</p>
      <div className="inline-form inline-form--fields">
        <Field label="First day">
          <input className="input" type="date" value={first} onChange={(e) => setFirst(e.target.value)} />
        </Field>
        <Field label="Last day">
          <input className="input" type="date" value={last} min={first} onChange={(e) => setLast(e.target.value)} />
        </Field>
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!changed || !first !== !last}>
          Save
        </ActionButton>
      </div>
    </form>
  );
}
