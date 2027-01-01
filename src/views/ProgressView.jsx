// Staff: pick a class, then a student, and give stars, set levels, comment or exchange points.
// Teachers get the classes they teach; Management and the Principal get every class.
import { useCallback, useState } from "react";
import { CalendarX, ChevronLeft, ChevronRight, Download, Gift, Plus, Star, TrendingUp, Users, X } from "lucide-react";
import { attendanceApi, progressApi } from "../api/endpoints";
import StudentMatches from "../components/StudentMatches";
import StudentReport, { LevelMeter } from "../components/StudentReport";
import { StarBoard, ValuePicker } from "../components/Values";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, SearchField } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { LEVELS, fullName, matchStudents, periodLabel, plural, schoolQuarters, schoolYear, toDay } from "../lib/domain";

const fetchClasses = () => attendanceApi.classes();

export default function ProgressView({ notify, params }) {
  const classes = useResource(fetchClasses, { interval: 0 });
  const [picked, setPicked] = useState(() => Number(params?.get("class")) || null);
  const [query, setQuery] = useState("");
  const [student, setStudent] = useState(null); // found by name: opened right away
  const [reportOf, setReportOf] = useState(null); // the student whose report card is open
  const students = useResource(attendanceApi.students, { interval: 0 });

  if (classes.loading) return <LoadingState label="Loading classes…" />;
  if (!classes.data) return <ErrorState error={classes.error} onRetry={classes.reload} />;
  if (reportOf) {
    return (
      <div className="page">
        <button type="button" className="btn btn--ghost btn--sm section-gap--sm" onClick={() => setReportOf(null)}>
          <ChevronLeft size={16} aria-hidden="true" />
          Back
        </button>
        <StudentReport studentId={reportOf} notify={notify} />
      </div>
    );
  }
  const only = classes.data.length === 1 ? classes.data[0] : null;
  const cls = only ?? classes.data.find((c) => c.id === picked);
  if (cls) {
    return (
      <div className="page">
        {!only && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => (setPicked(null), setStudent(null))}>
            <ChevronLeft size={16} aria-hidden="true" />
            All classes
          </button>
        )}
        <PageHeader eyebrow={periodLabel(cls.period)} icon={TrendingUp} title={cls.name} description={`${cls.teacher?.label ?? "No teacher"} · Parents see everything you add about their own child.`} />
        <ClassSheet key={cls.id} classId={cls.id} notify={notify} student={student} />
      </div>
    );
  }
  const q = query.trim().toLowerCase();
  const people = matchStudents(students.data, query);
  const shown = classes.data.filter((c) => !q || `${c.name} ${c.teacher?.label ?? ""} ${periodLabel(c.period)}`.toLowerCase().includes(q));
  return (
    <div className="page">
      <PageHeader eyebrow="Progress" icon={TrendingUp} title="Student progress" description="Give stars, set levels and write comments. Parents see everything you add about their own child." />
      {classes.data.length === 0 ? (
        <EmptyState icon={CalendarX} title="No classes yet">
          Classes you teach appear here.
        </EmptyState>
      ) : (
        <>
          <div className="page-tabs page-tabs--field">
            <SearchField id="progress-search" query={query} setQuery={setQuery} label="Find a student or class" placeholder="Student, class or teacher" />
          </div>
          <StudentMatches found={people} classes={classes.data} onOpen={(c, s) => (setPicked(c.id), setStudent(s.student_id), window.scrollTo({ top: 0 }))} onReport={(s) => (setReportOf(s.student_id), window.scrollTo({ top: 0 }))} />
          {shown.length === 0 && people.length === 0 && <p className="muted">Nothing matches.</p>}
          <ul className="attendance-classes">
            {shown.map((c) => (
              <li key={c.id}>
                <button type="button" className="attendance-class" onClick={() => (setPicked(c.id), window.scrollTo({ top: 0 }))}>
                  <span className="attendance-class__text">
                    <span className="attendance-class__name">{c.name}</span>
                    <span className="attendance-class__teacher">
                      {periodLabel(c.period)} · {c.teacher?.label ?? "No teacher"} · {plural(c.student_count, "student")}
                    </span>
                  </span>
                  <ChevronRight size={18} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function ClassSheet({ classId, notify, student: found }) {
  const fetcher = useCallback(() => progressApi.classSheet(classId), [classId]);
  const sheet = useResource(fetcher, { interval: 30000 });
  const [openId, setOpenId] = useState(found);

  if (sheet.loading) return <LoadingState label="Loading the class…" />;
  if (!sheet.data) return <ErrorState error={sheet.error} onRetry={sheet.reload} />;
  const { skills, students } = sheet.data;
  const student = students.find((s) => s.student_id === openId);
  if (student) return <StudentPanel {...{ classId, skills, student, notify }} reload={sheet.reload} onBack={() => setOpenId(null)} />;

  return (
    <>
      {students.length > 0 && <StarBoard {...{ classId, students, notify }} reload={sheet.reload} />}
      <Skills {...{ classId, skills, notify }} reload={sheet.reload} />
      {students.length > 0 && <AllReports classId={classId} notify={notify} />}
      {students.length === 0 ? (
        <EmptyState icon={Users} title="No students in this class yet">
          Students appear here as soon as they're signed up.
        </EmptyState>
      ) : (
        <ul className="attendance-classes">
          {students.map((s) => (
            <li key={s.student_id}>
              <button type="button" className="attendance-class" onClick={() => (setOpenId(s.student_id), window.scrollTo({ top: 0 }))}>
                <span className="attendance-class__text">
                  <span className="attendance-class__name">{fullName(s)}</span>
                  <span className="attendance-class__teacher">
                    {[s.stars_week > 0 && `${plural(s.stars_week, "star")} this week`, `${s.stars} in total`, `${plural(s.points_left, "point")} left`].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <ChevronRight size={18} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

// Every report card of the class as one PDF, each student on a new page.
function AllReports({ classId, notify }) {
  const today = toDay(new Date());
  const ranges = [schoolYear(today), ...schoolQuarters(today)].filter((r) => r.from <= today);
  const [index, setIndex] = useState(0);
  const { run, busy } = useAction(notify);
  const { from, to } = ranges[index];
  return (
    <div className="inline-form section-gap">
      <select className="input input--sm" aria-label="Dates for the report cards" value={index} onChange={(e) => setIndex(Number(e.target.value))}>
        {ranges.map((r, i) => (
          <option key={r.label} value={i}>
            {r.label}
          </option>
        ))}
      </select>
      <ActionButton className="btn btn--ghost" busy={busy === "pdf"} onClick={() => run("pdf", () => progressApi.classReportsPdf(classId, from, to), { success: "The report cards were downloaded." })}>
        <Download size={16} aria-hidden="true" />
        Download all report cards
      </ActionButton>
    </div>
  );
}

// What this class works on, e.g. Reading or Memorization. Levels are set per student.
function Skills({ classId, skills, notify, reload }) {
  const [name, setName] = useState("");
  const [removing, setRemoving] = useState(null);
  const { run, busy } = useAction(notify);
  return (
    <section className="panel section-gap" aria-labelledby="skills-title">
      <h2 id="skills-title" className="panel__title">
        What this class works on
      </h2>
      <p className="panel__subtitle">Add each part of the curriculum you want to track, such as Reading or Memorization.</p>
      <ul className="chip-list section-gap--sm">
        {skills.map((s) => (
          <li key={s.id} className="chip chip--static">
            {s.name}
            <button type="button" className="chip__remove" onClick={() => setRemoving(s)} aria-label={`Remove ${s.name}`}>
              <X size={13} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      {removing && (
        <ConfirmStrip
          title={`Remove ${removing.name}?`}
          body="Every level recorded for it is deleted too. This can't be undone."
          confirmLabel="Remove"
          busy={busy === "remove"}
          onCancel={() => setRemoving(null)}
          onConfirm={() => run("remove", () => progressApi.removeSkill(removing.id), { after: () => (setRemoving(null), reload()) })}
        />
      )}
      <form
        className="inline-form"
        onSubmit={async (e) => {
          e.preventDefault();
          if (await run("add", () => progressApi.addSkill(classId, name.trim()), { after: reload })) setName("");
        }}
      >
        <input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="New item to track" placeholder="For example: Memorization, Juz Amma" />
        <ActionButton type="submit" className="btn btn--ghost" busy={busy === "add"} disabled={!name.trim()}>
          <Plus size={16} aria-hidden="true" />
          Add
        </ActionButton>
      </form>
    </section>
  );
}

function StudentPanel({ classId, skills, student: s, notify, reload, onBack }) {
  const { run, busy } = useAction(notify);
  const [version, setVersion] = useState(0);
  const [stars, setStars] = useState(0);
  const [reason, setReason] = useState(null);
  const [comment, setComment] = useState("");
  const [prize, setPrize] = useState("");
  const [points, setPoints] = useState("1");
  const refresh = () => {
    setVersion((v) => v + 1);
    reload();
  };
  const levelOf = (skillId) => s.levels.find((l) => l.skill_id === skillId)?.level ?? 0;
  const act = async (key, action, success, clear) => {
    if (await run(key, action, { success, after: refresh })) clear?.();
  };

  return (
    <>
      <button type="button" className="btn btn--ghost btn--sm" onClick={onBack}>
        <ChevronLeft size={16} aria-hidden="true" />
        Back to the class
      </button>
      <h2 className="section-heading__title section-gap--sm">{fullName(s)}</h2>
      <div className="tool-grid">
        <form
          className="panel tool"
          onSubmit={(e) => {
            e.preventDefault();
            act("stars", () => progressApi.giveStars(classId, s.student_id, stars, reason), `${s.first_name} got ${plural(stars, "star")}.`, () => setStars(0));
          }}
        >
          <h3 className="tool__title">Give stars</h3>
          <div className="star-input" role="radiogroup" aria-label="Number of stars">
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} type="button" role="radio" aria-checked={stars === n} aria-label={plural(n, "star")} className={n <= stars ? "is-on" : undefined} onClick={() => setStars(n)}>
                <Star size={28} fill={n <= stars ? "currentColor" : "none"} aria-hidden="true" />
              </button>
            ))}
          </div>
          <ValuePicker value={reason} onChange={setReason} />
          <ActionButton type="submit" className="btn btn--primary" busy={busy === "stars"} disabled={!stars || !reason}>
            Give stars
          </ActionButton>
        </form>

        <form
          className="panel tool"
          onSubmit={(e) => {
            e.preventDefault();
            act("redeem", () => progressApi.redeem(classId, s.student_id, Number(points), prize.trim()), "Points exchanged.", () => setPrize(""));
          }}
        >
          <h3 className="tool__title">Exchange points</h3>
          <p className="muted">
            {s.stars} stars so far. <strong>{plural(s.points_left, "point")} left to spend.</strong>
          </p>
          <Field label="Prize">
            <input className="input" value={prize} maxLength={80} onChange={(e) => setPrize(e.target.value)} placeholder="Sticker book" />
          </Field>
          <Field label="Points">
            <input className="input" type="number" min="1" max={Math.max(1, s.points_left)} value={points} onChange={(e) => setPoints(e.target.value)} />
          </Field>
          <ActionButton type="submit" className="btn btn--ghost" busy={busy === "redeem"} disabled={!prize.trim() || !(Number(points) >= 1) || s.points_left < 1}>
            <Gift size={16} aria-hidden="true" />
            Exchange
          </ActionButton>
        </form>

        <form
          className="panel tool"
          onSubmit={(e) => {
            e.preventDefault();
            act("comment", () => progressApi.comment(classId, s.student_id, comment.trim()), "Comment saved.", () => setComment(""));
          }}
        >
          <h3 className="tool__title">Comment for the parents</h3>
          <textarea className="input" rows={5} maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Comment" placeholder={`How is ${s.first_name} doing?`} />
          <ActionButton type="submit" className="btn btn--primary" busy={busy === "comment"} disabled={!comment.trim()}>
            Save comment
          </ActionButton>
        </form>
      </div>

      {skills.length > 0 && (
        <section className="panel section-gap" aria-label="Levels">
          <h3 className="tool__title">Levels</h3>
          <ul className="rows">
            {skills.map((k) => (
              <li key={k.id} className="rows__item">
                <div className="rows__main">
                  <p className="rows__title">{k.name}</p>
                  <LevelMeter level={levelOf(k.id)} />
                </div>
                <select
                  className="input input--sm level-select"
                  aria-label={`Level in ${k.name}`}
                  value={levelOf(k.id)}
                  disabled={busy === `level-${k.id}`}
                  onChange={(e) => act(`level-${k.id}`, () => progressApi.setLevel(k.id, s.student_id, Number(e.target.value)), "Level saved.")}
                >
                  <option value={0} disabled>
                    Set level…
                  </option>
                  {Object.entries(LEVELS).map(([n, label]) => (
                    <option key={n} value={n}>
                      {label}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </section>
      )}
      <StudentReport studentId={s.student_id} notify={notify} version={version} onUndo={refresh} />
    </>
  );
}
