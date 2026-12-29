// Principal: bring students and attendance over from the school's Excel workbook. The file is read
// and shown first; nothing is saved until "Import".
import { useState } from "react";
import { CircleCheck, FileUp, TriangleAlert } from "lucide-react";
import { importApi } from "../api/endpoints";
import { ActionButton, Field, PageHeader } from "../components/ui";
import { useAction } from "../lib/hooks";
import { fullName, periodLabel, plural } from "../lib/domain";

export default function ImportView({ notify, navigate }) {
  const [preview, setPreview] = useState(null);
  const [choice, setChoice] = useState([]); // per table: class id, "new" or "skip"
  const [result, setResult] = useState(null);
  const { run, busy } = useAction(notify);

  const read = async (file) => {
    if (!file) return;
    setResult(null);
    const p = await run("read", () => importApi.preview(file));
    if (!p) return;
    setPreview(p);
    setChoice(p.tables.map((t) => (t.class_id ? String(t.class_id) : "new")));
  };
  const chosen = (preview?.tables ?? []).map((t, i) => ({ ...t, pick: choice[i] })).filter((t) => t.pick !== "skip");
  const students = new Map(chosen.flatMap((t) => t.students.map((s) => [fullName(s).toLowerCase(), s.state])));
  const marks = chosen.reduce((n, t) => n + t.students.reduce((m, s) => m + Object.keys(s.marks).length, 0), 0);

  const submit = async () => {
    const tables = chosen.map(({ pick, sheet, period, students: list }) => ({
      sheet,
      period,
      class_id: pick === "new" ? null : Number(pick),
      students: list.map(({ first_name, last_name, marks: m }) => ({ first_name, last_name, marks: m })),
    }));
    const r = await run("import", () => importApi.run(tables), { success: "Import finished." });
    if (r) {
      setResult(r);
      setPreview(null);
      window.scrollTo({ top: 0 });
    }
  };

  return (
    <div className="page">
      <PageHeader
        eyebrow="Principal"
        icon={FileUp}
        title="Import from Excel"
        description="Upload the attendance workbook: one sheet per teacher, with a table for each period. You'll see what was found before anything is saved."
      />
      {result && <Result r={result} navigate={navigate} />}
      <section className="panel section-gap" aria-label="Choose the file">
        <Field label="Attendance workbook (.xlsx)" hint="Marks already in the app are never changed, and no emails are sent.">
          <input className="input input--file" type="file" accept=".xlsx" disabled={busy === "read"} onChange={(e) => (read(e.target.files[0]), (e.target.value = ""))} />
        </Field>
        {busy === "read" && <p className="muted">Reading the file…</p>}
      </section>

      {preview && (
        <>
          {(preview.similar_names.length > 0 || preview.hidden_rows > 0 || Object.keys(preview.unknown_marks).length > 0) && (
            <section className="panel section-gap" aria-labelledby="check-title">
              <h2 id="check-title" className="panel__title">
                <TriangleAlert size={18} aria-hidden="true" /> Please check
              </h2>
              <ul className="check-list">
                {preview.similar_names.map(([a, b]) => (
                  <li key={`${a}|${b}`}>
                    <strong>{a}</strong> and <strong>{b}</strong> look alike. If they're the same child, make the spelling match in Excel and upload again.
                  </li>
                ))}
                {preview.hidden_rows > 0 && <li>{plural(preview.hidden_rows, "row")} hidden in Excel will be left out.</li>}
                {Object.entries(preview.unknown_marks).map(([text, n]) => (
                  <li key={text}>
                    “{text}” isn't a known mark ({n}×), so it will be left blank.
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section className="panel" aria-labelledby="tables-title">
            <h2 id="tables-title" className="panel__title">
              Which class is each table?
            </h2>
            <p className="panel__subtitle">Classes are matched by teacher and period. New classes start as drafts, hidden from families until you publish them.</p>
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
                    {t.students.some((s) => s.state === "ambiguous") && (
                      <p className="muted">More than one child already has this name, so they'll be skipped: {t.students.filter((s) => s.state === "ambiguous").map(fullName).join(", ")}</p>
                    )}
                  </div>
                  <select className="input input--sm level-select" aria-label={`Class for ${t.sheet}, ${periodLabel(t.period)}`} value={choice[i]} onChange={(e) => setChoice((c) => c.map((x, n) => (n === i ? e.target.value : x)))}>
                    <option value="new">Create a new class</option>
                    {preview.classes
                      .filter((c) => c.period === t.period)
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                          {c.teacher ? ` (${c.teacher})` : ""}
                        </option>
                      ))}
                    <option value="skip">Don't import</option>
                  </select>
                </li>
              ))}
            </ul>
            <div className="panel__footer">
              <ActionButton className="btn btn--primary" busy={busy === "import"} disabled={chosen.length === 0} onClick={submit}>
                Import {plural(students.size, "student")} and {marks} marks
              </ActionButton>
              <button type="button" className="btn btn--ghost" onClick={() => setPreview(null)}>
                Cancel
              </button>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function Result({ r, navigate }) {
  return (
    <section className="panel section-gap" aria-labelledby="result-title">
      <h2 id="result-title" className="panel__title">
        <CircleCheck size={18} aria-hidden="true" /> Import finished
      </h2>
      <p>
        {plural(r.students_created, "new student")}, {plural(r.enrolled, "class place")}, {plural(r.classes_created, "new class", "es")} and {plural(r.marks_added, "attendance mark")} added.
      </p>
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
      <p className="muted section-gap--sm">Next, link each child to their parent's account on the People page as parents sign up.</p>
      <button type="button" className="btn btn--ghost btn--sm" onClick={() => navigate("people")}>
        Go to People
      </button>
    </section>
  );
}
