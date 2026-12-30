// Parents tell the school a child won't come. On that day the child is marked "Other" with the
// reason in each of their classes, so nobody has to call or email.
import { useState } from "react";
import { CalendarX, Users } from "lucide-react";
import { absencesApi, calendarApi, familyApi } from "../api/endpoints";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, fullName, toDay } from "../lib/domain";

const LONG = { weekday: "long", month: "long", day: "numeric" };

// The next class days: from the calendar when it's filled in, otherwise simply the next Sundays.
function nextDays(classDays) {
  const now = new Date();
  const today = toDay(now);
  const fromCalendar = classDays.filter((d) => d >= today).slice(0, 10);
  if (fromCalendar.length > 0) return fromCalendar;
  const first = (7 - now.getDay()) % 7;
  return Array.from({ length: 10 }, (_, i) => toDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() + first + 7 * i)));
}

export default function AbsencesView({ notify, navigate }) {
  const students = useResource(familyApi.students, { interval: 0 });
  const mine = useResource(absencesApi.mine, { interval: 60000 });
  const calendar = useResource(calendarApi.get, { interval: 0 });
  const { run, busy } = useAction(notify);
  if (students.loading || calendar.loading) return <LoadingState label="Loading…" />;
  if (!students.data) return <ErrorState error={students.error} onRetry={students.reload} />;
  const name = (id) => fullName(students.data.find((s) => s.id === id));

  return (
    <div className="page">
      <PageHeader eyebrow="Family" icon={CalendarX} title="Report an absence" description="We tell your child's teachers. You won't get an absence email for that day." />
      {students.data.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No children yet"
          action={
            <button type="button" className="btn btn--primary" onClick={() => navigate("children")}>
              Add a child
            </button>
          }
        />
      ) : (
        <AbsenceForm
          students={students.data}
          days={nextDays(calendar.data?.class_days ?? [])}
          busy={busy === "report"}
          onSubmit={(ids, day, note) =>
            run(
              "report",
              async () => {
                for (const student_id of ids) await absencesApi.report({ student_id, day, note });
                return true;
              },
              { success: "Thank you. The teachers will see it.", after: mine.reload }
            )
          }
        />
      )}
      {mine.data?.length > 0 && (
        <section className="panel section-gap" aria-labelledby="reported-title">
          <h2 id="reported-title" className="panel__title">
            Reported
          </h2>
          <ul className="rows">
            {mine.data.map((a) => (
              <li key={a.id} className="rows__item">
                <div className="rows__main">
                  <p className="rows__title">
                    {name(a.student_id)}: {a.note}
                  </p>
                  <p className="muted">{formatDay(a.day, LONG)}</p>
                </div>
                {a.can_cancel ? (
                  <ActionButton className="btn btn--ghost btn--sm" busy={busy === `cancel-${a.id}`} onClick={() => run(`cancel-${a.id}`, () => absencesApi.cancel(a.id), { success: "Cancelled.", after: mine.reload })}>
                    Cancel
                  </ActionButton>
                ) : (
                  <span className="muted">The teacher has it</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function AbsenceForm({ students, days, busy, onSubmit }) {
  const [ids, setIds] = useState(() => (students.length === 1 ? [students[0].id] : []));
  const [day, setDay] = useState(days[0]);
  const [note, setNote] = useState("");
  const toggle = (id) => setIds((x) => (x.includes(id) ? x.filter((i) => i !== id) : [...x, id]));
  return (
    <form
      className="panel stack"
      onSubmit={async (e) => {
        e.preventDefault();
        if (await onSubmit(ids, day, note.trim())) setNote("");
      }}
    >
      {students.length > 1 && (
        <fieldset className="choices">
          <legend className="field__label">Who won't come?</legend>
          {students.map((s) => (
            <label key={s.id} className="check">
              <input type="checkbox" checked={ids.includes(s.id)} onChange={() => toggle(s.id)} />
              {s.first_name}
            </label>
          ))}
        </fieldset>
      )}
      <Field label="Which day?">
        <select className="input" value={day} onChange={(e) => setDay(e.target.value)}>
          {days.map((d) => (
            <option key={d} value={d}>
              {formatDay(d, LONG)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Reason" hint="A word or two is enough, such as “Sick” or “Travel”. Please leave out medical details.">
        <input className="input" value={note} maxLength={100} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div>
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={ids.length === 0 || !note.trim()}>
          Report {ids.length > 1 ? "absences" : "absence"}
        </ActionButton>
      </div>
    </form>
  );
}
