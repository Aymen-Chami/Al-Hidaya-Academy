// The school calendar. Anyone can read it and add it to their phone; Management and the Principal
// keep the dates. Sundays with class come from the first and last day, minus "No class" dates.
// One month at a time: the grid shows where the dates fall, the list below says what they are.
import { useState } from "react";
import { CalendarDays, ChevronLeft, ChevronRight, Download, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { calendarApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, formatDays, plural, toDay } from "../lib/domain";

const KINDS = { no_class: { label: "No class", tone: "danger" }, exam: { label: "Exam", tone: "warning" }, event: { label: "Event", tone: "info" } };
const monthName = (m) => formatDay(`${m}-01`, { month: "long", year: "numeric" });
const addMonths = (m, n) => {
  const [y, mo] = m.split("-").map(Number);
  return toDay(new Date(y, mo - 1 + n, 1)).slice(0, 7);
};

// Attendance already taken on a new day off comes back as a question instead of an error.
const askAboutMarks = async (save) => {
  try {
    await save();
    return { saved: true };
  } catch (e) {
    if (e.code !== "MARKS_EXIST") throw e;
    return { conflict: e };
  }
};

export default function CalendarView({ notify }) {
  const { user } = useAuth();
  const admin = isAdmin(user);
  const cal = useResource(calendarApi.get, { interval: 60000 });
  const [adding, setAdding] = useState(false);
  const [picked, setPicked] = useState(null); // "2027-01"; null until a month is chosen
  const { run, busy } = useAction(notify);
  if (cal.loading) return <LoadingState label="Loading the calendar…" />;
  if (!cal.data) return <ErrorState error={cal.error} onRetry={cal.reload} />;

  const today = toDay(new Date());
  const { class_days, events } = cal.data;
  const all = [...class_days, ...events.flatMap((e) => [e.first_day, e.last_day])].sort();
  const first = all[0]?.slice(0, 7);
  const last = all.at(-1)?.slice(0, 7);
  const now = today.slice(0, 7);
  const month = picked ?? (first && now < first ? first : now > last ? last : now);
  const dated = events.filter((e) => e.first_day.slice(0, 7) <= month && e.last_day.slice(0, 7) >= month).sort((a, b) => a.first_day.localeCompare(b.first_day));
  const sundays = class_days.filter((d) => d.startsWith(month));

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
            const r = await run("add", () => askAboutMarks(() => calendarApi.add(fields)), {
              success: ({ saved }) => saved && (fields.announce ? "Added, and the email is on its way." : "Added."),
              after: cal.reload,
            });
            if (r?.saved) setAdding(false);
            return r?.conflict;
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
          </div>
          <p className="muted">Subscribing keeps up with changes. A downloaded file doesn't.</p>
          <section className="panel calendar-month" aria-labelledby="month-title">
            <div className="calendar-month__head">
              <button type="button" className="icon-btn" aria-label="Previous month" disabled={month <= (first < now ? first : now)} onClick={() => setPicked(addMonths(month, -1))}>
                <ChevronLeft size={20} aria-hidden="true" />
              </button>
              <h2 id="month-title" className="panel__title" aria-live="polite">
                {monthName(month)}
              </h2>
              <button type="button" className="icon-btn" aria-label="Next month" disabled={month >= (last > now ? last : now)} onClick={() => setPicked(addMonths(month, 1))}>
                <ChevronRight size={20} aria-hidden="true" />
              </button>
            </div>
            <div className="calendar-month__body">
              <MonthGrid month={month} today={today} sundays={sundays} events={dated} />
              <div>
                <ul className="rows">
                  {dated.map((e) => (
                    <CalendarRow key={e.id} entry={{ ...e, key: `event-${e.id}` }} admin={admin} run={run} busy={busy} reload={cal.reload} />
                  ))}
                  <li className="rows__item rows__item--wrap">
                    <span className="calendar-day">{sundays.length > 0 ? sundays.map((d) => Number(d.slice(8))).join(", ") : "None"}</span>
                    <p className="rows__main">Sunday School</p>
                    <Pill>Class</Pill>
                  </li>
                </ul>
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

// Six weeks at most, Sunday first. Colors repeat what the list says in words, so screen readers skip it.
function MonthGrid({ month, today, sundays, events }) {
  const [y, m] = month.split("-").map(Number);
  const blanks = new Date(y, m - 1, 1).getDay();
  const count = new Date(y, m, 0).getDate();
  return (
    <div className="month-grid" aria-hidden="true">
      {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => (
        <span key={d} className="month-grid__name">
          {d}
        </span>
      ))}
      {Array.from({ length: count }, (_, i) => {
        const day = `${month}-${String(i + 1).padStart(2, "0")}`;
        const on = events.filter((e) => e.first_day <= day && e.last_day >= day);
        const kind = on.find((e) => e.kind === "no_class")?.kind ?? on.find((e) => e.kind === "exam")?.kind ?? on[0]?.kind ?? (sundays.includes(day) ? "class" : undefined);
        return (
          <span key={day} className={cx("month-grid__day", day === today && "is-today")} data-kind={kind} style={i === 0 ? { gridColumnStart: blanks + 1 } : undefined}>
            {i + 1}
          </span>
        );
      })}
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
              const r = await run(e.key, () => askAboutMarks(() => calendarApi.edit(e.id, fields)), { success: ({ saved }) => saved && "Saved.", after: reload });
              if (r?.saved) setMode(null);
              return r?.conflict;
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
            body={e.kind === "no_class" ? "Class days return to these dates. Nobody is emailed, so post an announcement if parents were told." : "It disappears from the calendar for everyone."}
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
    ...(!saved && { announce: false }),
  }));
  const over = Boolean(f.first_day) && (f.last_day || f.first_day) < toDay(new Date());
  const [conflict, setConflict] = useState(null);
  const bind = (key) => ({ value: f[key], onChange: (e) => (setConflict(null), setF((x) => ({ ...x, [key]: e.target.value }))) });
  const submit = async (clear) => {
    const fields = { ...f, title: f.title.trim(), last_day: f.last_day || f.first_day, ...(!saved && { announce: f.announce && !over }) };
    setConflict((await onSubmit(clear ? { ...fields, clear_marks: true } : fields)) ?? null);
  };
  return (
    <form className={cx("stack", !saved && "panel section-gap")} onSubmit={(e) => (e.preventDefault(), submit(false))}>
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
      {!saved && !over && (
        <label className="check">
          <input type="checkbox" checked={f.announce} onChange={(e) => setF((x) => ({ ...x, announce: e.target.checked }))} />
          <span>
            Tell parents and staff
            <span className="table__sub">Posts an announcement and emails it right away.</span>
          </span>
        </label>
      )}
      {conflict && (
        <ConfirmStrip
          title={conflict.message}
          body={`A day without class can't have attendance. Continuing removes ${plural(conflict.details.marks, "mark")}. To keep them, change the dates instead.`}
          confirmLabel="Remove attendance and save"
          busy={busy}
          onCancel={() => setConflict(null)}
          onConfirm={() => submit(true)}
        />
      )}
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
