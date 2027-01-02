// Attendance: a list of classes with their progress for a date, then one class at a time. Teachers get the classes they teach; Management and the
// Principal get all of them (the server decides). "One day" is quick marking, good on a phone;
// "Full sheet" is the students × dates grid the school used to keep in Excel. Every change saves
// straight away.
import { useCallback, useId, useState } from "react";
import { CalendarCheck, CalendarX, CheckCheck, ChevronLeft, ChevronRight, Download, Eraser, FileText, HeartPulse, TriangleAlert, Users } from "lucide-react";
import { attendanceApi, safetyApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import SundayField from "../components/SundayField";
import StudentMatches from "../components/StudentMatches";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, SearchField, Segmented, StatusPill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { ATTENDANCE, PERIODS, formatDay, fullName, lastSunday, matchStudents, periodLabel, plural, schoolQuarters } from "../lib/domain";
import { ClassSafety, SafetyDetails } from "../components/SafetyInfo";
import { cx } from "../lib/cx";
import { useDayOff } from "../lib/daysOff";

const STATUSES = Object.keys(ATTENDANCE);
const REASON_HINT = "Reason: sick, travel, snow…";
const VIEWS = [
  { value: "day", label: "One day" },
  { value: "sheet", label: "Full sheet" },
];

export default function AttendanceView({ notify, navigate, params }) {
  const { user } = useAuth();
  const [day, setDay] = useState(lastSunday);
  const [period, setPeriod] = useState("all");
  const [query, setQuery] = useState("");
  const [reporting, setReporting] = useState(false);
  const fetcher = useCallback(() => attendanceApi.classes(day), [day]);
  const classes = useResource(fetcher, { interval: 15000 });
  const off = useDayOff(day);

  const students = useResource(attendanceApi.students, { interval: 0 });
  const dateField = <SundayField day={day} setDay={setDay} />;
  const marked = (classes.data ?? []).some((c) => c.marked_count > 0);
  const offNotice = off && (
    <p className="notice">
      <CalendarX size={18} aria-hidden="true" />
      <span>
        No class on {formatDay(day, { weekday: "long", month: "long", day: "numeric" })}: {off.title}.{" "}
        {marked ? "Some marks were saved for this day. You can clear them, but not add more." : isAdmin(user) ? "To take attendance anyway, change the date on the Calendar page." : "There's no attendance to take."}
      </span>
    </p>
  );

  // The class being marked is part of the address (#/attendance?class=4), so Home can link
  // straight to it and the phone's Back button returns to the list.
  const openId = Number(params.get("class"));
  const open = openId && classes.data?.find((c) => c.id === openId);
  if (openId && classes.loading) return <LoadingState label="Loading the class…" />;
  if (open) {
    const back = () => {
      navigate("attendance");
      classes.reload();
    };
    return <ClassAttendance key={openId} cls={open} day={day} dateField={dateField} offNotice={offNotice} onBack={back} notify={notify} lookFor={Number(params.get("student"))} />;
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Attendance"
        icon={CalendarCheck}
        title="Attendance"
        description="Pick a date, then open a class to mark its students. Parents see their own child's on time, tardy and absent marks."
        actions={
          classes.data?.length > 0 && (
            <button type="button" className="btn btn--ghost" aria-expanded={reporting} onClick={() => setReporting((r) => !r)}>
              <FileText size={16} aria-hidden="true" />
              Quarterly report
            </button>
          )
        }
      />
      {reporting && <ReportPanel classes={classes.data ?? []} day={day} notify={notify} onClose={() => setReporting(false)} />}
      <ClassList
        {...{ classes, day, dateField, offNotice, closed: Boolean(off) && !marked, period, setPeriod, query, setQuery, students: students.data }}
        emptyText={isAdmin(user) ? "Add a class first, then take attendance here." : "Once you have a class, you can take its attendance here."}
        onOpen={(c, s) => navigate(`attendance?class=${c.id}${s ? `&student=${s.student_id}` : ""}`)}
      />
    </div>
  );
}

// Download a PDF for a quarter. Choosing a quarter fills in the dates, which can then be adjusted.
function ReportPanel({ classes, day, notify, onClose }) {
  const quarters = schoolQuarters(day);
  const [quarter, setQuarter] = useState(() => quarters.find((q) => day >= q.from && day <= q.to));
  const [from, setFrom] = useState(quarter.from);
  const [to, setTo] = useState(quarter.to);
  const [classId, setClassId] = useState("");
  const { run, busy } = useAction(notify);

  const submit = (e) => {
    e.preventDefault();
    const query = { start: from, end: to, quarter: quarter.number, ...(classId && { class_id: classId }) };
    run("report", () => attendanceApi.report(query), { success: "The report was downloaded." });
  };

  return (
    <section className="panel attendance-report-panel" aria-labelledby="report-title">
      <h2 id="report-title" className="panel__title">
        Quarterly attendance report
      </h2>
      <p className="panel__subtitle">A PDF with each student's marks, totals and attendance rate. Adjust the dates if your quarter starts or ends on a different day.</p>
      <form className="attendance-report" onSubmit={submit}>
        <Field label="Quarter">
          <select
            className="input"
            value={quarter.number}
            onChange={(e) => {
              const next = quarters[Number(e.target.value) - 1];
              setQuarter(next);
              setFrom(next.from);
              setTo(next.to);
            }}
          >
            {quarters.map((q) => (
              <option key={q.number} value={q.number}>
                {q.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="From">
          <input className="input" type="date" value={from} max={to} required onChange={(e) => setFrom(e.target.value)} />
        </Field>
        <Field label="To">
          <input className="input" type="date" value={to} min={from} required onChange={(e) => setTo(e.target.value)} />
        </Field>
        <Field label="Classes">
          <select className="input" value={classId} onChange={(e) => setClassId(e.target.value)}>
            <option value="">All classes</option>
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {periodLabel(c.period)} · {c.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="attendance-report__actions">
          <ActionButton type="submit" className="btn btn--primary" busy={busy === "report"}>
            <Download size={16} aria-hidden="true" />
            Download PDF
          </ActionButton>
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Close
          </button>
        </div>
      </form>
    </section>
  );
}

// Every class this person can mark, grouped by period, with how far along each one is.
function ClassList({ classes, day, dateField, offNotice, closed, period, setPeriod, query, setQuery, students, emptyText, onOpen }) {
  const searchId = useId();
  const all = classes.data ?? [];
  const q = query.trim().toLowerCase();
  const found = all.filter((c) => !q || c.name.toLowerCase().includes(q) || (c.teacher?.label ?? "").toLowerCase().includes(q));
  const people = matchStudents(students, query);
  const periods = PERIODS.filter((p) => all.some((c) => c.period === p));
  const tab = periods.includes(period) ? period : "all";
  const shown = tab === "all" ? found : found.filter((c) => c.period === tab);
  const withStudents = all.filter((c) => c.student_count > 0);
  const done = withStudents.filter((c) => c.marked_count >= c.student_count).length;

  if (closed) {
    return (
      <>
        <div className="attendance-toolbar">{dateField}</div>
        {offNotice}
      </>
    );
  }
  return (
    <>
      <div className="attendance-toolbar">
        {dateField}
        {all.length > 0 && <SearchField id={searchId} query={query} setQuery={setQuery} label="Find a student or class" placeholder="Student, class or teacher" />}
      </div>
      {offNotice}
      <StudentMatches found={people} classes={all} onOpen={onOpen} />
      {periods.length > 1 && (
        <div className="attendance-periods">
          <Segmented
            label="Period"
            value={tab}
            onChange={setPeriod}
            options={[{ value: "all", label: "All classes" }, ...periods.map((p) => ({ value: p, label: p === "year" ? "Year-long" : periodLabel(p) }))]}
          />
        </div>
      )}

      {classes.loading ? (
        <LoadingState label="Loading classes…" />
      ) : !classes.data ? (
        <ErrorState error={classes.error} onRetry={classes.reload} />
      ) : all.length === 0 ? (
        <EmptyState icon={CalendarX} title="No classes yet">
          {emptyText}
        </EmptyState>
      ) : shown.length === 0 ? (
        people.length === 0 && (
          <EmptyState icon={CalendarX} title="Nothing matches">
            Try another name or period.
          </EmptyState>
        )
      ) : (
        <>
          <p className="attendance-hint">
            {formatDay(day, { weekday: "long", month: "long", day: "numeric" })}: {done} of {plural(withStudents.length, "class", "es")} fully marked
          </p>
          {PERIODS.filter((p) => shown.some((c) => c.period === p)).map((p) => (
            <section key={p} className="attendance-group" aria-label={periodLabel(p)}>
              <h2 className="attendance-group__title">{periodLabel(p)}</h2>
              <ul className="attendance-classes">
                {shown
                  .filter((c) => c.period === p)
                  .map((c) => (
                    <li key={c.id}>
                      <button type="button" className="attendance-class" onClick={() => onOpen(c)}>
                        <span className="attendance-class__text">
                          <span className="attendance-class__name">{c.name}</span>
                          <span className="attendance-class__teacher">{c.teacher?.label ?? "No teacher"}</span>
                        </span>
                        <Progress cls={c} />
                        <ChevronRight size={18} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </>
      )}
    </>
  );
}

function Progress({ cls: { student_count: total, marked_count: marked } }) {
  const [tone, text] =
    total === 0 ? ["neutral", "No students"] : marked === 0 ? ["draft", "Not marked"] : marked < total ? ["warning", `${marked} of ${total}`] : ["success", "Done"];
  return <span className={`status-pill status-pill--${tone}`}>{text}</span>;
}

function ClassAttendance({ cls, day, dateField, offNotice, onBack, notify, lookFor }) {
  const fetcher = useCallback(() => attendanceApi.sheet(cls.id), [cls.id]);
  const sheet = useResource(fetcher, { interval: 15000 });
  const fetchSafety = useCallback(() => safetyApi.classList(cls.id), [cls.id]);
  const safetyList = useResource(fetchSafety, { interval: 0 });
  const { run } = useAction(notify);
  const [view, setView] = useState("day");
  const [safety, setSafety] = useState(false);
  // Marks being saved, shown at once: "studentId|day" → status or null.
  const [saving, setSaving] = useState({});

  const marks = Object.fromEntries((sheet.data?.records ?? []).map((r) => [`${r.student_id}|${r.day}`, r.status]));
  const markOf = (studentId, d) => {
    const key = `${studentId}|${d}`;
    return (key in saving ? saving[key] : marks[key]) ?? null;
  };
  const notes = Object.fromEntries((sheet.data?.records ?? []).map((r) => [`${r.student_id}|${r.day}`, r.note]));
  const noteOf = (studentId, d) => notes[`${studentId}|${d}`] ?? "";

  // From the class a student was in before this one: shown, but not changed here.
  const earlier = Object.fromEntries((sheet.data?.earlier ?? []).map((m) => [`${m.student_id}|${m.day}`, m]));
  const earlierOf = (studentId, d) => (markOf(studentId, d) ? null : earlier[`${studentId}|${d}`]);

  // Why a student is marked Other. Resolves to true once it's saved.
  const saveNote = (studentId, d, note) =>
    run(`note:${studentId}|${d}`, async () => {
      await attendanceApi.save(cls.id, d, [{ student_id: studentId, status: "other", note: note || null }]);
      await sheet.reload();
      return true;
    });

  const save = (d, changes) => {
    const keys = changes.map((c) => `${c.student_id}|${d}`);
    run(`${d}:${keys.join()}`, async () => {
      setSaving((s) => ({ ...s, ...Object.fromEntries(changes.map((c, i) => [keys[i], c.status])) }));
      try {
        await attendanceApi.save(cls.id, d, changes);
      } finally {
        await sheet.reload();
        setSaving((s) => Object.fromEntries(Object.entries(s).filter(([k]) => !keys.includes(k))));
      }
    });
  };

  const students = sheet.data?.students ?? [];
  const safetyOf = Object.fromEntries((safetyList.data ?? []).map((c) => [c.student_id, c.safety]));
  const props = { students, markOf, earlierOf, noteOf, save, savingKeys: saving };

  return (
    <div className="page">
      <div className="class-bar">
        <button type="button" className="btn btn--ghost btn--sm" onClick={onBack}>
          <ChevronLeft size={16} aria-hidden="true" />
          All classes
        </button>
        <button type="button" className="btn btn--ghost btn--sm" aria-expanded={safety} onClick={() => setSafety((v) => !v)}>
          <HeartPulse size={16} aria-hidden="true" />
          Safety information
        </button>
      </div>
      <PageHeader title={cls.name} description={`${periodLabel(cls.period)} · ${cls.teacher?.label ?? "No teacher"} · Changes save right away`} />
      {safety && <ClassSafety list={safetyList} />}
      {safetyList.error && !safetyList.data && !safety && (
        <p className="notice notice--danger" role="alert">
          <span>
            Allergies couldn't be loaded, so none are shown below.{" "}
            <button type="button" className="btn btn--link" onClick={safetyList.reload}>
              Try again
            </button>
          </span>
        </p>
      )}
      <div className="attendance-toolbar attendance-toolbar--class">
        {dateField}
        <Segmented label="View" options={VIEWS} value={view} onChange={setView} />
      </div>
      {offNotice}

      {sheet.loading ? (
        <LoadingState label="Loading the class…" />
      ) : !sheet.data ? (
        <ErrorState error={sheet.error} onRetry={sheet.reload} />
      ) : students.length === 0 ? (
        <EmptyState icon={Users} title="No students in this class yet">
          Students appear here as soon as they're signed up.
        </EmptyState>
      ) : view === "day" ? (
        <DayView {...props} key={day} day={day} safetyOf={safetyOf} saveNote={saveNote} lookFor={lookFor} />
      ) : (
        <SheetView {...props} days={[...new Set([...[...sheet.data.records, ...sheet.data.earlier].map((r) => r.day), day])].sort()} />
      )}
    </div>
  );
}

function DayView({ students, markOf, earlierOf, noteOf, save, saveNote, savingKeys, day, safetyOf, lookFor }) {
  const [clearing, setClearing] = useState(false);
  const scrollTo = useCallback((row) => row?.scrollIntoView({ block: "center" }), []);
  const marked = students.filter((s) => markOf(s.student_id, day));
  const [reasonForAll, setReasonForAll] = useState(null); // text while marking the rest as Other
  const [justOther, setJustOther] = useState(null); // the child whose reason field gets the cursor
  const [noteFor, setNoteFor] = useState(null); // the child whose medical note is open
  const unmarked = students.filter((s) => !markOf(s.student_id, day) && !earlierOf(s.student_id, day));
  const markRest = (status, note = null) => save(day, unmarked.map((s) => ({ student_id: s.student_id, status, note })));
  const everyone = unmarked.length === students.length;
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
          <div className="attendance-day__rest">
            <button type="button" className="btn btn--primary" onClick={() => markRest("on_time")}>
              <CheckCheck size={18} aria-hidden="true" />
              {everyone ? "Mark everyone on time" : `Mark the other ${unmarked.length} on time`}
            </button>
            <select className="input" aria-label="Mark everyone who isn't marked yet as something else" value="" onChange={(e) => (e.target.value === "other" ? setReasonForAll("") : markRest(e.target.value))}>
              <option value="" disabled>
                Or as…
              </option>
              {STATUSES.filter((s) => s !== "on_time").map((s) => (
                <option key={s} value={s}>
                  {ATTENDANCE[s].label}
                </option>
              ))}
            </select>
          </div>
        )}
        {marked.length > 0 && !clearing && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setClearing(true)}>
            <Eraser size={16} aria-hidden="true" />
            Clear all marks
          </button>
        )}
      </div>
      {clearing && marked.length > 0 && (
        <ConfirmStrip
          title={`Clear ${marked.length === 1 ? "the mark" : `all ${marked.length} marks`} for this day?`}
          body="Parents stop seeing them too, and any reasons are removed. Absence emails that were already sent can't be taken back."
          confirmLabel="Clear all"
          onCancel={() => setClearing(false)}
          onConfirm={() => {
            save(day, marked.map((s) => ({ student_id: s.student_id, status: null })));
            setClearing(false);
          }}
        />
      )}
      {reasonForAll !== null && unmarked.length > 0 && (
        <form
          className="reason-all"
          onSubmit={(e) => {
            e.preventDefault();
            markRest("other", reasonForAll.trim() || null);
            setReasonForAll(null);
          }}
        >
          <Field label={`Why? This goes on ${everyone ? "everyone" : `the other ${unmarked.length}`}.`} optional>
            <input className="input" value={reasonForAll} maxLength={100} placeholder={REASON_HINT} onChange={(e) => setReasonForAll(e.target.value)} autoFocus />
          </Field>
          <div className="inline-form">
            <button type="submit" className="btn btn--primary">
              Mark {unmarked.length} as Other
            </button>
            <button type="button" className="btn btn--ghost" onClick={() => setReasonForAll(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {everyone && <p className="attendance-hint">Mark everyone on time, then change only the children who were late or absent.</p>}
      <ul className="attendance-list">
        {students.map((s) => {
          const mark = markOf(s.student_id, day);
          const safety = safetyOf[s.student_id];
          const noteOpen = noteFor === s.student_id;
          const before = earlierOf(s.student_id, day);
          return (
            <li key={s.student_id} ref={s.student_id === lookFor ? scrollTo : undefined} className={cx("attendance-row", s.student_id === lookFor && "is-found")}>
              <span className="attendance-row__name">
                {fullName(s)} {s.enrollment_status === "pending" && <StatusPill status="pending" short />}
                {safety?.allergies && (
                  <button
                    type="button"
                    className="icon-btn icon-btn--danger attendance-row__alert"
                    aria-expanded={noteOpen}
                    aria-label={`Medical note for ${fullName(s)}`}
                    title="Allergy or medical note"
                    onClick={() => setNoteFor(noteOpen ? null : s.student_id)}
                  >
                    <TriangleAlert size={18} aria-hidden="true" />
                  </button>
                )}
                {before && <span className="attendance-row__before">{`${ATTENDANCE[before.status].label} in ${before.class_name}, before changing class`}</span>}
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
                    onClick={() => {
                      setJustOther(status === "other" && mark !== status ? s.student_id : null);
                      save(day, [{ student_id: s.student_id, status: mark === status ? null : status }]);
                    }}
                  >
                    {ATTENDANCE[status].label}
                  </button>
                ))}
              </span>
              {mark === "other" && (
                <ReasonField name={fullName(s)} saved={noteOf(s.student_id, day)} focus={justOther === s.student_id} onSave={(note) => saveNote(s.student_id, day, note)} />
              )}
              {noteOpen && safety && (
                <div className="attendance-row__note">
                  <SafetyDetails s={safety} />
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// A short reason beside an Other mark. Saves when you leave the field or press Enter.
function ReasonField({ name, saved, focus, onSave }) {
  const [draft, setDraft] = useState(null); // null = showing what's saved
  const [savedNow, setSavedNow] = useState(false);
  const commit = async () => {
    const note = draft?.trim();
    if (draft === null || note === saved) return setDraft(null);
    if (await onSave(note)) {
      setDraft(null);
      setSavedNow(true);
    }
    return undefined;
  };
  return (
    <span className="attendance-row__reason">
      <input
        className="input input--sm"
        aria-label={`Why ${name} is marked Other`}
        placeholder={REASON_HINT}
        maxLength={100}
        value={draft ?? saved}
        autoFocus={focus}
        onChange={(e) => (setDraft(e.target.value), setSavedNow(false))}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
      <span className="muted" role="status">
        {savedNow && "Saved"}
      </span>
    </span>
  );
}

function SheetView({ students, markOf, earlierOf, noteOf, save, savingKeys, days }) {
  return (
    <>
      <p className="attendance-hint">To add a date, choose it above. It joins the sheet when you mark the first student.</p>
      {students.some((s) => days.some((d) => earlierOf(s.student_id, d))) && <p className="attendance-hint">* From the class the student was in before.</p>}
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
                  const before = earlierOf(s.student_id, d);
                  return (
                    <td key={d}>
                      <select
                        className={cx("attendance-cell", (mark || before) && `is-${mark ?? before.status}`)}
                        aria-label={[fullName(s), formatDay(d), noteOf(s.student_id, d)].filter(Boolean).join(", ")}
                        title={before ? `From ${before.class_name}` : noteOf(s.student_id, d) || undefined}
                        value={mark ?? ""}
                        disabled={`${s.student_id}|${d}` in savingKeys}
                        onChange={(e) => save(d, [{ student_id: s.student_id, status: e.target.value || null }])}
                      >
                        <option value="">{before ? `${ATTENDANCE[before.status].label}*` : "–"}</option>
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
                    {days.filter((d) => (markOf(s.student_id, d) ?? earlierOf(s.student_id, d)?.status) === status).length}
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
