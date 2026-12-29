// Attendance for one class at a time. Teachers get the classes they teach; Management and the
// Principal get all of them (the server decides). "One day" is quick marking, good on a phone;
// "Full sheet" is the students × dates grid the school used to keep in Excel. Every change saves
// straight away.
import { useCallback, useState } from "react";
import { CalendarCheck, CalendarX, Users } from "lucide-react";
import { attendanceApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import { EmptyState, ErrorState, Field, LoadingState, PageHeader, Segmented, StatusPill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { ATTENDANCE, formatDay, fullName, lastSunday, periodLabel, toDay } from "../lib/domain";
import { cx } from "../lib/cx";

const STATUSES = Object.keys(ATTENDANCE);
const VIEWS = [
  { value: "day", label: "One day" },
  { value: "sheet", label: "Full sheet" },
];

export default function AttendanceView({ notify }) {
  const { user } = useAuth();
  const classes = useResource(attendanceApi.classes, { interval: 30000 });
  const [picked, setPicked] = useState(null);

  if (classes.loading) return <LoadingState label="Loading attendance…" />;
  if (!classes.data) return <ErrorState error={classes.error} onRetry={classes.reload} />;

  const current = classes.data.find((c) => c.id === picked) ?? classes.data[0];
  return (
    <div className="page">
      <PageHeader
        eyebrow="Attendance"
        icon={CalendarCheck}
        title="Attendance"
        description="Pick a class and a date, then mark each student. Changes save right away, and parents see their own child's on time, tardy and absent marks."
      />
      {!current ? (
        <EmptyState icon={CalendarX} title="No classes yet">
          {isAdmin(user) ? "Add a class first, then take attendance here." : "Once you have a class, you can take its attendance here."}
        </EmptyState>
      ) : (
        <ClassAttendance key={current.id} classes={classes.data} current={current} onPick={setPicked} notify={notify} />
      )}
    </div>
  );
}

function ClassAttendance({ classes, current, onPick, notify }) {
  const fetcher = useCallback(() => attendanceApi.sheet(current.id), [current.id]);
  const sheet = useResource(fetcher, { interval: 15000 });
  const { run } = useAction(notify);
  const [day, setDay] = useState(lastSunday);
  const [view, setView] = useState("day");
  // Marks being saved, shown at once: "studentId|day" → status or null.
  const [saving, setSaving] = useState({});

  const marks = Object.fromEntries((sheet.data?.records ?? []).map((r) => [`${r.student_id}|${r.day}`, r.status]));
  const markOf = (studentId, d) => {
    const key = `${studentId}|${d}`;
    return (key in saving ? saving[key] : marks[key]) ?? null;
  };

  const save = (d, changes) => {
    const keys = changes.map((c) => `${c.student_id}|${d}`);
    run(`${d}:${keys.join()}`, async () => {
      setSaving((s) => ({ ...s, ...Object.fromEntries(changes.map((c, i) => [keys[i], c.status])) }));
      try {
        await attendanceApi.save(current.id, d, changes);
      } finally {
        await sheet.reload();
        setSaving((s) => Object.fromEntries(Object.entries(s).filter(([k]) => !keys.includes(k))));
      }
    });
  };

  const students = sheet.data?.students ?? [];
  const props = { students, markOf, save, savingKeys: saving };

  return (
    <>
      <div className="attendance-toolbar">
        <Field label="Class" className="attendance-toolbar__class">
          <select className="input" value={current.id} onChange={(e) => onPick(Number(e.target.value))}>
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {periodLabel(c.period)} · {c.name}
                {c.teacher ? ` (${c.teacher.label})` : ""}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Date">
          <input className="input" type="date" value={day} max={toDay(new Date())} onChange={(e) => e.target.value && setDay(e.target.value)} />
        </Field>
        <Segmented label="View" options={VIEWS} value={view} onChange={setView} />
      </div>

      {sheet.loading ? (
        <LoadingState label="Loading the class…" />
      ) : !sheet.data ? (
        <ErrorState error={sheet.error} onRetry={sheet.reload} />
      ) : students.length === 0 ? (
        <EmptyState icon={Users} title="No students in this class yet">
          Students appear here as soon as they're signed up.
        </EmptyState>
      ) : view === "day" ? (
        <DayView {...props} day={day} />
      ) : (
        <SheetView {...props} days={[...new Set([...sheet.data.records.map((r) => r.day), day])].sort()} />
      )}
    </>
  );
}

function DayView({ students, markOf, save, savingKeys, day }) {
  const unmarked = students.filter((s) => !markOf(s.student_id, day));
  return (
    <section className="panel" aria-labelledby="attendance-day">
      <div className="attendance-day__head">
        <h2 id="attendance-day" className="panel__title">
          {formatDay(day, { weekday: "long", month: "long", day: "numeric", year: "numeric" })}
        </h2>
        <p className="panel__subtitle">
          {students.length - unmarked.length} of {students.length} marked
        </p>
        {unmarked.length > 0 && (
          <select
            className="input input--sm attendance-day__rest"
            aria-label="Mark everyone who isn't marked yet"
            value=""
            onChange={(e) => save(day, unmarked.map((s) => ({ student_id: s.student_id, status: e.target.value })))}
          >
            <option value="" disabled>
              Mark the rest as…
            </option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {ATTENDANCE[s].label}
              </option>
            ))}
          </select>
        )}
      </div>
      <ul className="attendance-list">
        {students.map((s) => {
          const mark = markOf(s.student_id, day);
          return (
            <li key={s.student_id} className="attendance-row">
              <span className="attendance-row__name">
                {fullName(s)} {s.enrollment_status === "pending" && <StatusPill status="pending" short />}
              </span>
              <span className="attendance-marks" role="group" aria-label={`Attendance for ${fullName(s)}`}>
                {STATUSES.map((status) => (
                  <button
                    key={status}
                    type="button"
                    className={cx("attendance-mark", mark === status && `is-${status}`)}
                    aria-pressed={mark === status}
                    disabled={`${s.student_id}|${day}` in savingKeys}
                    title={mark === status ? "Press again to clear" : undefined}
                    onClick={() => save(day, [{ student_id: s.student_id, status: mark === status ? null : status }])}
                  >
                    {ATTENDANCE[status].label}
                  </button>
                ))}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function SheetView({ students, markOf, save, savingKeys, days }) {
  return (
    <>
      <p className="attendance-hint">To add a date, choose it above. It joins the sheet when you mark the first student.</p>
      <div className="attendance-sheet" tabIndex={0} role="region" aria-label="Attendance sheet">
        <table>
          <thead>
            <tr>
              <th scope="col">Student</th>
              {days.map((d) => (
                <th key={d} scope="col">
                  {formatDay(d, { month: "short", day: "numeric" })}
                </th>
              ))}
              {STATUSES.map((s) => (
                <th key={s} scope="col" className="attendance-sheet__total">
                  {ATTENDANCE[s].label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {students.map((s) => (
              <tr key={s.student_id}>
                <th scope="row">{fullName(s)}</th>
                {days.map((d) => {
                  const mark = markOf(s.student_id, d);
                  return (
                    <td key={d}>
                      <select
                        className={cx("attendance-cell", mark && `is-${mark}`)}
                        aria-label={`${fullName(s)}, ${formatDay(d)}`}
                        value={mark ?? ""}
                        disabled={`${s.student_id}|${d}` in savingKeys}
                        onChange={(e) => save(d, [{ student_id: s.student_id, status: e.target.value || null }])}
                      >
                        <option value="">–</option>
                        {STATUSES.map((status) => (
                          <option key={status} value={status}>
                            {ATTENDANCE[status].label}
                          </option>
                        ))}
                      </select>
                    </td>
                  );
                })}
                {STATUSES.map((status) => (
                  <td key={status} className="attendance-sheet__total">
                    {days.filter((d) => markOf(s.student_id, d) === status).length}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
