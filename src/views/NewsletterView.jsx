// Teachers write what each class covered on a Sunday; staff see which classes are still missing.
import { useCallback, useState } from "react";
import { CalendarX, Newspaper } from "lucide-react";
import { newsletterApi } from "../api/endpoints";
import { isAdmin, isPrincipal, useAuth } from "../auth/context";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import ValueWeeks from "../components/ValueWeeks";
import { useAction, useResource } from "../lib/hooks";
import { useDayOff } from "../lib/daysOff";
import { formatDate, formatDay, lastSunday, periodLabel, plural, toDay } from "../lib/domain";

// The 20 most recent Sundays, newest first.
function recentSundays() {
  const [y, m, d] = lastSunday().split("-").map(Number);
  return Array.from({ length: 20 }, (_, i) => toDay(new Date(y, m - 1, d - 7 * i)));
}

export default function NewsletterView({ notify, onChanged }) {
  const { user } = useAuth();
  const [sundays] = useState(recentSundays);
  const [sunday, setSunday] = useState(sundays[0]);
  const fetcher = useCallback(() => newsletterApi.classes(sunday), [sunday]);
  const classes = useResource(fetcher, { interval: 60000 });
  const off = useDayOff(sunday);
  const missing = (classes.data ?? []).filter((c) => c.missing).length;
  return (
    <div className="page">
      <PageHeader eyebrow="Newsletter" icon={Newspaper} title="Weekly newsletter" description={isAdmin(user) ? "What each class covered. You can correct any of them, and the teacher's name stays on it. On Tuesday morning it appears in the parents' app, and each family gets one email with only the periods their own children attend. Later changes show in the app, but aren't emailed. Teachers who haven't written theirs are reminded on Monday morning." : "Write one entry for each period you teach, by the end of Monday. On Tuesday morning it appears in the parents' app, and each family gets one email with only the periods their own children attend. Later changes show in the app, but aren't emailed. Teachers who haven't written theirs are reminded on Monday morning."} />
      {isPrincipal(user) && <ValueWeeks notify={notify} />}
      <Field label="Week of" className="page-tabs page-tabs--field">
        <select className="input" value={sunday} onChange={(e) => setSunday(e.target.value)}>
          {sundays.map((s) => (
            <option key={s} value={s}>
              {formatDay(s, { weekday: "long", month: "long", day: "numeric", year: "numeric" })}
            </option>
          ))}
        </select>
      </Field>
      {classes.loading ? (
        <LoadingState label="Loading classes…" />
      ) : !classes.data ? (
        <ErrorState error={classes.error} onRetry={classes.reload} />
      ) : classes.data.length === 0 ? (
        <EmptyState icon={CalendarX} title="No classes yet">
          Classes you teach appear here.
        </EmptyState>
      ) : (
        <>
          {off && <p className="notice">There was no class this Sunday ({off.title}), so no newsletter is needed.</p>}
          {missing > 0 && <p className="notice">{plural(missing, "newsletter")} still needed for this Sunday.</p>}
          <div className="stack">
            {classes.data.map((c) => (
              <ClassNewsletter
                key={`${c.id}-${sunday}`}
                cls={c}
                sunday={sunday}
                notify={notify}
                reload={() => {
                  classes.reload();
                  onChanged();
                }}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function ClassNewsletter({ cls: c, sunday, notify, reload }) {
  const [editing, setEditing] = useState(false);
  const [covered, setCovered] = useState(c.covered ?? "");
  const [homework, setHomework] = useState(c.homework ?? "");
  const { run, busy } = useAction(notify);
  const submit = async (e) => {
    e.preventDefault();
    const fields = { covered: covered.trim(), homework: homework.trim() || null };
    if (await run("save", async () => (await newsletterApi.save(c.id, sunday, fields), true), { success: "Newsletter saved.", after: reload })) setEditing(false);
  };
  return (
    <section className="panel" aria-label={c.name}>
      <div className="report__bar">
        <div className="rows__main">
          <h2 className="panel__title">{c.name}</h2>
          <p className="panel__subtitle">
            {periodLabel(c.period)} · {c.teacher?.label ?? "No teacher"}
            {c.updated_at && ` · saved ${formatDate(c.updated_at)}`}
          </p>
        </div>
        {c.covered ? <Pill tone="success">Written</Pill> : c.missing ? <Pill tone="danger">Needed</Pill> : <Pill>Not written</Pill>}
        {!editing && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setEditing(true)}>
            {c.covered ? "Edit" : "Write"}
          </button>
        )}
      </div>
      {editing ? (
        <form className="stack section-gap--sm" onSubmit={submit}>
          <Field label="What we covered">
            <textarea className="input" rows={5} maxLength={4000} value={covered} onChange={(e) => setCovered(e.target.value)} autoFocus />
          </Field>
          <Field label="Homework or what to practice" optional>
            <textarea className="input" rows={2} maxLength={2000} value={homework} onChange={(e) => setHomework(e.target.value)} />
          </Field>
          <div className="inline-form">
            <ActionButton type="submit" className="btn btn--primary" busy={busy === "save"} disabled={!covered.trim()}>
              Save
            </ActionButton>
            <button type="button" className="btn btn--ghost" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        c.covered && <NewsletterText covered={c.covered} homework={c.homework} />
      )}
    </section>
  );
}

export function NewsletterText({ covered, homework }) {
  return (
    <div className="section-gap--sm">
      <p className="prewrap">{covered}</p>
      {homework && (
        <p className="prewrap">
          <strong>To practice: </strong>
          {homework}
        </p>
      )}
    </div>
  );
}
