// Principal: bring in a student list, or attendance from the school's workbook, from Excel. The file
// is read and shown first; nothing is saved until "Import".
import { useState } from "react";
import { CircleCheck, FileSpreadsheet, FileUp, TriangleAlert } from "lucide-react";
import { importApi, yearApi } from "../api/endpoints";
import { ActionButton, Field, PageHeader } from "../components/ui";
import { useAction } from "../lib/hooks";
import { fullName, periodLabel, plural } from "../lib/domain";

const PERIODS = ["1", "2", "3", "year"];

export default function ImportView({ notify, navigate }) {
  const [preview, setPreview] = useState(null);
  const [kind, setKind] = useState("students"); // which part of the file to import
  const [result, setResult] = useState(null);
  const { run, busy } = useAction(notify);

  const read = async (file) => {
    if (!file) return;
    setResult(null);
    setPreview(null);
    const p = await run("read", () => importApi.preview(file));
    if (!p) return;
    setPreview(p);
    setKind(p.groups.length > 0 ? "students" : "attendance");
  };
  const submit = async (action) => {
    const r = await run("import", action, { success: "Import finished." });
    if (r) {
      setResult(r);
      setPreview(null);
      window.scrollTo({ top: 0 });
    }
  };
  const Tables = kind === "students" ? StudentGroups : AttendanceTables;

  return (
    <div className="page">
      <PageHeader eyebrow="Principal" icon={FileUp} title="Import from Excel" description="Upload a student list or the attendance workbook. You'll see what was found before anything is saved." />
      {result && <Result r={result} navigate={navigate} />}
      <section className="panel section-gap" aria-label="Choose the file">
        <Field label="Excel file (.xlsx)" hint="Nobody is removed, marks already in the app are never changed, and no emails are sent.">
          <input className="input input--file" type="file" accept=".xlsx" disabled={busy === "read"} onChange={(e) => (read(e.target.files[0]), (e.target.value = ""))} />
        </Field>
        {busy === "read" && <p className="muted">Reading the file…</p>}
        <p className="section-gap--sm">For a student list, start from one of these. Only First name and Last name are required. Parent email connects a child to their parent's account.</p>
        <div className="year-panel__actions section-gap--sm">
          <a className="btn btn--ghost btn--sm" href={yearApi.currentExcelUrl} download>
            <FileSpreadsheet size={15} aria-hidden="true" />
            This year's list
          </a>
          <a className="btn btn--ghost btn--sm" href={yearApi.blankExcelUrl} download>
            <FileSpreadsheet size={15} aria-hidden="true" />
            Empty list
          </a>
        </div>
      </section>

      {preview && (
        <>
          {preview.groups.length > 0 && preview.tables.length > 0 && (
            <fieldset className="panel section-gap choices">
              <legend className="sr-only">What to import</legend>
              {[
                ["students", "Student list", "Children, parents and classes"],
                ["attendance", "Attendance marks", "Only to bring back attendance that was cleared"],
              ].map(([value, label, hint]) => (
                <label key={value} className="check">
                  <input type="radio" name="kind" checked={kind === value} onChange={() => setKind(value)} />
                  <span>
                    {label}
                    <span className="table__sub">{hint}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          <PleaseCheck preview={preview} kind={kind} />
          <Tables key={kind} preview={preview} busy={busy === "import"} onSubmit={submit} onCancel={() => setPreview(null)} />
        </>
      )}
    </div>
  );
}

function PleaseCheck({ preview, kind }) {
  const list = kind === "students";
  const problems = [
    ...preview.similar_names.map(([a, b]) => (
      <li key={`${a}|${b}`}>
        <strong>{a}</strong> and <strong>{b}</strong> look alike. If they're the same child, make the spelling match in Excel and upload again.
      </li>
    )),
    preview.hidden_rows > 0 && <li key="hidden">{plural(preview.hidden_rows, "row")} hidden in Excel will be left out.</li>,
    list && preview.without_class > 0 && <li key="without">{plural(preview.without_class, "row")} with a status such as Waitlist or Left class: the child is added without that class.</li>,
    ...(list ? [] : Object.entries(preview.unknown_marks)).map(([text, n]) => (
      <li key={text}>
        “{text}” isn't a known mark ({n}×), so it will be left blank.
      </li>
    )),
  ].filter(Boolean);
  if (problems.length === 0) return null;
  return (
    <section className="panel section-gap" aria-labelledby="check-title">
      <h2 id="check-title" className="panel__title">
        <TriangleAlert size={18} aria-hidden="true" /> Please check
      </h2>
      <ul className="check-list">{problems}</ul>
    </section>
  );
}

const names = (students, state) => students.filter((s) => s.state === state).map(fullName).join(", ");

function ClassSelect({ label, value, onChange, classes, period, canCreate = true }) {
  return (
    <select className="input input--sm level-select" aria-label={`Class for ${label}`} value={value} onChange={(e) => onChange(e.target.value)}>
      {canCreate && <option value="new">Create a new class</option>}
      {classes
        .filter((c) => !period || c.period === period)
        .map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
            {period ? "" : `, ${periodLabel(c.period)}`}
            {c.teacher ? ` (${c.teacher})` : ""}
          </option>
        ))}
      <option value="skip">Don't import</option>
    </select>
  );
}

function Footer({ busy, disabled, onSubmit, onCancel, children }) {
  return (
    <div className="panel__footer">
      <ActionButton className="btn btn--primary" busy={busy} disabled={disabled} onClick={onSubmit}>
        {children}
      </ActionButton>
      <button type="button" className="btn btn--ghost" onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}

function StudentGroups({ preview, busy, onSubmit, onCancel }) {
  const [picks, setPicks] = useState(() => preview.groups.map((g) => ({ to: g.class_id ? String(g.class_id) : "new", period: g.period ?? "" })));
  const set = (i, change) => setPicks((all) => all.map((p, n) => (n === i ? { ...p, ...change } : p)));
  const chosen = preview.groups.map((g, i) => ({ ...g, ...picks[i] })).filter((g) => g.to !== "skip");
  const children = new Set(chosen.flatMap((g) => g.students.map((s) => `${fullName(s)}|${s.email}`.toLowerCase())));
  const noPeriod = chosen.some((g) => g.class_name && g.to === "new" && !g.period);
  const submit = () =>
    onSubmit(() =>
      importApi.runStudents(
        chosen.map((g) => ({
          class_name: g.class_name,
          period: g.period || null,
          class_id: g.class_name && g.to !== "new" ? Number(g.to) : null,
          students: g.students.map(({ number, first_name, last_name, email }) => ({ number, first_name, last_name, email })),
        }))
      )
    );
  return (
    <section className="panel" aria-labelledby="tables-title">
      <h2 id="tables-title" className="panel__title">
        Check the classes
      </h2>
      <p className="panel__subtitle">Children are approved in their class right away. New classes start as drafts without a teacher, hidden from families until you publish them.</p>
      <ul className="rows">
        {preview.groups.map((g, i) => {
          const label = g.class_name || "Children without a class";
          const count = (n, text) => n > 0 && `${n} ${text}`;
          return (
            <li key={`${g.class_name}-${g.period}`} className="rows__item rows__item--wrap">
              <div className="rows__main">
                <p className="rows__title">
                  {label}
                  {g.period && `, ${periodLabel(g.period)}`}
                </p>
                <p className="muted">
                  {[plural(g.students.length, "student"), count(g.students.filter((s) => s.state === "new").length, "new"), count(g.students.filter((s) => s.links).length, "to connect to a parent's account")]
                    .filter(Boolean)
                    .join(", ")}
                </p>
                {names(g.students, "ambiguous") && <p className="muted">More than one child already has this name, so they'll be skipped: {names(g.students, "ambiguous")}</p>}
                {names(g.students, "other_family") && <p className="muted">A child with this name belongs to another parent's account, so they'll be skipped: {names(g.students, "other_family")}</p>}
              </div>
              <div className="import-pick">
                {g.class_name && !g.period && picks[i].to === "new" && (
                  <select className="input input--sm" aria-label={`Period for ${label}`} value={picks[i].period} onChange={(e) => set(i, { period: e.target.value })}>
                    <option value="">Choose a period</option>
                    {PERIODS.map((p) => (
                      <option key={p} value={p}>
                        {periodLabel(p)}
                      </option>
                    ))}
                  </select>
                )}
                {g.class_name && <ClassSelect label={label} value={picks[i].to} onChange={(to) => set(i, { to })} classes={preview.classes} period={g.period} />}
              </div>
            </li>
          );
        })}
      </ul>
      <Footer busy={busy} disabled={chosen.length === 0 || noPeriod} onSubmit={submit} onCancel={onCancel}>
        Import {plural(children.size, "student")}
      </Footer>
    </section>
  );
}

function AttendanceTables({ preview, busy, onSubmit, onCancel }) {
  const [choice, setChoice] = useState(() => preview.tables.map((t) => (t.class_id ? String(t.class_id) : "new")));
  const chosen = preview.tables.map((t, i) => ({ ...t, pick: choice[i] })).filter((t) => t.pick !== "skip");
  const students = new Set(chosen.flatMap((t) => t.students.map((s) => fullName(s).toLowerCase())));
  const marks = chosen.reduce((n, t) => n + t.students.reduce((m, s) => m + Object.keys(s.marks).length, 0), 0);
  const submit = () =>
    onSubmit(() =>
      importApi.run(
        chosen.map(({ pick, sheet, period, students: list }) => ({
          sheet,
          period,
          class_id: pick === "new" ? null : Number(pick),
          students: list.map(({ first_name, last_name, marks: m }) => ({ first_name, last_name, marks: m })),
        }))
      )
    );
  return (
    <section className="panel" aria-labelledby="tables-title">
      <h2 id="tables-title" className="panel__title">
        Which class is each table?
      </h2>
      <p className="panel__subtitle">Classes are matched by teacher and period, or by the class's name. Children are added to the class if they aren't in it. New classes start as drafts, hidden from families until you publish them.</p>
      <ul className="rows">
        {preview.tables.map((t, i) => (
          <li key={`${t.sheet}-${t.period}-${i}`} className="rows__item rows__item--wrap">
            <div className="rows__main">
              <p className="rows__title">
                {t.sheet}, {periodLabel(t.period)}
              </p>
              <p className="muted">
                {plural(t.students.length, "student")}, {t.students.filter((s) => s.state === "new").length} new
              </p>
              {names(t.students, "ambiguous") && <p className="muted">More than one child already has this name, so they'll be skipped: {names(t.students, "ambiguous")}</p>}
            </div>
            <ClassSelect label={`${t.sheet}, ${periodLabel(t.period)}`} value={choice[i]} onChange={(to) => setChoice((c) => c.map((x, n) => (n === i ? to : x)))} classes={preview.classes} period={t.period} />
          </li>
        ))}
      </ul>
      <Footer busy={busy} disabled={chosen.length === 0} onSubmit={submit} onCancel={onCancel}>
        Import {plural(students.size, "student")} and {marks} marks
      </Footer>
    </section>
  );
}

function Result({ r, navigate }) {
  const added = [
    r.students_created > 0 && plural(r.students_created, "new student"),
    r.enrolled > 0 && plural(r.enrolled, "class place"),
    r.classes_created > 0 && plural(r.classes_created, "new class", "es"),
    r.linked > 0 && `${plural(r.linked, "child", "ren")} connected to a parent`,
    r.marks_added > 0 && plural(r.marks_added, "attendance mark"),
  ].filter(Boolean);
  return (
    <section className="panel section-gap" aria-labelledby="result-title">
      <h2 id="result-title" className="panel__title">
        <CircleCheck size={18} aria-hidden="true" /> Import finished
      </h2>
      <p className="section-gap--sm">{added.length > 0 ? `Added: ${added.join(", ")}.` : "Nothing new was added."}</p>
      {r.skipped.length > 0 && (
        <>
          <h3 className="report__heading">Not imported</h3>
          <ul className="check-list">
            {r.skipped.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </>
      )}
      <p className="muted section-gap--sm">Children who aren't connected to a parent yet are listed on the People page. Link them there as parents sign up.</p>
      <button type="button" className="btn btn--ghost btn--sm" onClick={() => navigate("people")}>
        Go to People
      </button>
    </section>
  );
}
