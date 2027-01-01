// Slower-moving numbers for the Principal and Management. What needs doing today is on Home.
import { useState } from "react";
import { ChartColumn, Download, Star } from "lucide-react";
import { reportsApi } from "../api/endpoints";
import { isPrincipal, useAuth } from "../auth/context";
import { AttendanceByClass, Families, Learning, ReportCards, Section, TuitionAhead } from "../components/AnalyticsPanels";
import { ChecklistItems } from "../components/AfterClass";
import { classColumn } from "../components/classColumn";
import DataTable from "../components/DataTable";
import PortalUse from "../components/PortalUse";
import { ActionButton, ErrorState, Field, LoadingState, PageHeader, Pill, Segmented } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, formatHours } from "../lib/domain";

const TABS = [
  { value: "attendance", label: "Attendance" },
  { value: "learning", label: "Learning" },
  { value: "enrollment", label: "Enrollment" },
  { value: "tuition", label: "Tuition", principal: true },
  { value: "families", label: "Families" },
  { value: "teachers", label: "Teachers", principal: true },
  { value: "portal", label: "Portal use", principal: true },
];

export default function ReportsView({ notify }) {
  const principal = isPrincipal(useAuth().user);
  const [tab, setTab] = useState("attendance");
  const res = useResource(reportsApi.get, { interval: 120000 });
  const more = useResource(reportsApi.analytics, { interval: 0 });
  const { run, busy } = useAction(notify);
  if (res.loading || more.loading) return <LoadingState label="Loading the reports…" />;
  if (!res.data) return <ErrorState error={res.error} onRetry={res.reload} />;
  if (!more.data) return <ErrorState error={more.error} onRetry={more.reload} />;
  const { seats, late, enrollment, teachers } = res.data;
  return (
    <div className="page">
      <PageHeader
        eyebrow="Students"
        icon={ChartColumn}
        title="Reports"
        description="How the school is doing. What needs doing today is on Home."
        actions={
          <ActionButton className="btn btn--ghost" busy={busy === "pdf"} onClick={() => run("pdf", reportsApi.pdf, { success: "The report was downloaded. It has no children's or parents' names." })}>
            <Download size={16} aria-hidden="true" />
            Download PDF
          </ActionButton>
        }
      />
      <div className="page-tabs">
        <Segmented label="Section" options={TABS.filter((t) => principal || !t.principal)} value={tab} onChange={setTab} />
      </div>
      <div className="stack">
        {tab === "attendance" && (
          <>
            <AttendanceByClass data={more.data.attendance} />
            <Late rows={late} />
            {principal && <FollowUpRule notify={notify} />}
          </>
        )}
        {tab === "learning" && (
          <>
            <ReportCards first={more.data.report_cards} notify={notify} />
            <Learning rows={more.data.learning} />
          </>
        )}
        {tab === "enrollment" && (
          <>
            <Seats rows={seats} />
            <Enrollment rows={enrollment} />
          </>
        )}
        {tab === "tuition" && <TuitionAhead data={more.data.tuition} />}
        {tab === "families" && <Families data={more.data.families} />}
        {tab === "portal" && <PortalUse notify={notify} />}
        {tab === "teachers" && teachers && (
          <>
            <Teachers rows={teachers} />
            <ChecklistItems notify={notify} />
          </>
        )}
      </div>
    </div>
  );
}

function seatNote(r) {
  if (r.waitlist > 0) return <Pill tone="warning">{r.waitlist} waiting</Pill>;
  if (r.students >= r.capacity) return <Pill>Full</Pill>;
  if (r.students <= r.capacity / 4) return <Pill tone="info">Nearly empty</Pill>;
  return <Pill tone="success">{r.capacity - r.students} open</Pill>;
}

function Seats({ rows }) {
  return (
    <Section title="Open seats and waitlists" subtitle="Where to add or combine a class." empty={rows.length === 0 && "No classes yet."}>
      <DataTable
        label="Open seats and waitlists"
        rows={rows}
        rowLabel={(r) => r.name}
        initialSort="note"
        columns={[
          classColumn,
          { key: "students", label: "Students", value: (r) => r.students, render: (r) => `${r.students} of ${r.capacity}` },
          // Waiting first, then the emptiest.
          { key: "note", label: "Seats", brief: true, value: (r) => (r.waitlist > 0 ? -r.waitlist : r.students / r.capacity), render: seatNote },
        ]}
      />
    </Section>
  );
}

function Late({ rows }) {
  const share = (r) => Math.round((100 * r.tardy) / r.marks);
  return (
    <Section title="Late arrivals" subtitle="This quarter. If one class stands out, look at its start time or drop-off." empty={rows.length === 0 && "No attendance this quarter yet."}>
      <DataTable
        label="Late arrivals"
        rows={rows}
        rowLabel={(r) => r.name}
        columns={[
          classColumn,
          { key: "tardy", label: "Tardy marks", value: (r) => r.tardy, render: (r) => `${r.tardy} of ${r.marks}` },
          { key: "share", label: "Late", brief: true, value: share, render: (r) => `${share(r)}%` },
        ]}
      />
    </Section>
  );
}

function Enrollment({ rows }) {
  return (
    <Section title="Enrollment" subtitle="Children approved in at least one class. Last year appears once there's a year to compare." empty={rows.length === 0 && "The app has just started recording this. The first month appears soon."}>
      <DataTable
        label="Enrollment by month"
        rows={rows}
        rowKey={(r) => r.month}
        rowLabel={(r) => formatDay(r.month, { month: "long" })}
        initialSort="month"
        columns={[
          { key: "month", label: "Month", brief: true, value: (r) => r.month, render: (r) => <strong>{formatDay(r.month, { month: "long", year: "numeric" })}</strong> },
          { key: "joined", label: "Joined", value: (r) => r.joined, render: (r) => r.joined },
          { key: "left", label: "Left", value: (r) => r.left, render: (r) => r.left },
          { key: "total", label: "Total", brief: true, value: (r) => r.total, render: (r) => r.total },
          { key: "last", label: "A year before", value: (r) => r.last_year ?? -1, render: (r) => r.last_year },
        ]}
      />
    </Section>
  );
}

// The rating is the average of the shares beside it, out of 5. One with nothing due yet is left out.
function Teachers({ rows }) {
  const [open, setOpen] = useState(null);
  const part = (a, b) => (b > 0 ? a / b : 2); // nothing due yet sorts last
  const share = (a, b) =>
    b > 0 && (
      <span className="share">
        <strong>{Math.round((100 * a) / b)}%</strong>
        <span className="table__sub">{`${a} of ${b}`}</span>
      </span>
    );
  return (
    <Section title="Teachers' rating" subtitle="The last 4 school days. Only the Principal sees this." empty={rows.length === 0 && "Appears once teachers have classes with students."}>
      <p className="muted section-gap--sm">The rating is the average of the parts below, and each counts the same. A part with nothing due yet is left out. It shows what was entered in the app, not how well someone teaches, so use it to see who needs a hand.</p>
      <details className="names section-gap--sm">
        <summary>What each part means</summary>
        <ul className="rating-parts">
          <li>Attendance: classes with every student marked.</li>
          <li>Stars: students given stars for our values.</li>
          <li>Progress: students with a new level or comment.</li>
          <li>Newsletter: written by the teacher before Tuesday at 9 am, when families get it.</li>
          <li>Answers: parents' messages answered within 2 days.</li>
          <li>Extras: hours recorded, and the lines you added to the checklist.</li>
        </ul>
      </details>
      <DataTable
        label="Teachers' rating"
        rows={rows}
        rowLabel={(r) => r.name}
        initialSort="name"
        renderDetail={(r) => open === r.id && <TeacherDetail t={r} />}
        columns={[
          { key: "name", label: "Teacher", brief: true, value: (r) => r.name, render: (r) => <strong>{r.name}</strong> },
          {
            key: "rating",
            label: "Rating",
            brief: true,
            value: (r) => r.score ?? -1,
            render: (r) =>
              r.score != null && (
                <span className="rating">
                  <Star size={16} aria-hidden="true" />
                  <strong>{(r.score / 20).toFixed(1)}</strong> of 5
                </span>
              ),
          },
          { key: "attendance", label: "Attendance", value: (r) => part(r.attendance_done, r.attendance_due), render: (r) => share(r.attendance_done, r.attendance_due) },
          { key: "stars", label: "Stars", value: (r) => part(r.starred, r.students), render: (r) => share(r.starred, r.students) },
          { key: "progress", label: "Progress", value: (r) => part(r.updated, r.students), render: (r) => share(r.updated, r.students) },
          { key: "newsletter", label: "Newsletter", value: (r) => part(r.newsletters_done, r.newsletters_due), render: (r) => share(r.newsletters_done, r.newsletters_due) },
          { key: "answers", label: "Answers", value: (r) => part(r.answers_done, r.answers_due), render: (r) => share(r.answers_done, r.answers_due) },
          { key: "checklist", label: "Extras", value: (r) => part(r.checklist_done, r.checklist_due), render: (r) => share(r.checklist_done, r.checklist_due) },
          {
            key: "more",
            label: "",
            end: true,
            render: (r) => (
              <button type="button" className="btn btn--ghost btn--sm" aria-expanded={open === r.id} aria-label={`More about ${r.name}`} onClick={() => setOpen(open === r.id ? null : r.id)}>
                {open === r.id ? "Close" : "More"}
              </button>
            ),
          },
        ]}
      />
    </Section>
  );
}

function TeacherDetail({ t }) {
  return (
    <div className="teacher-detail">
      <div>
        <h3 className="rows__title">Left from the last school day</h3>
        {t.left.length === 0 ? (
          <p className="muted">{t.attendance_due > 0 ? "Nothing, all done." : "No school day yet."}</p>
        ) : (
          <ul className="plain-list">
            {t.left.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="rows__title">Messages from parents</h3>
        <p>{t.typical_hours != null ? `Usually answers parents in ${formatHours(t.typical_hours)}.` : t.waiting === 0 && "Nothing to answer yet."}</p>
        {t.waiting > 0 && <p>{t.waiting === 1 ? "1 parent is" : `${t.waiting} parents are`} waiting for an answer now.</p>}
      </div>
    </div>
  );
}

function FollowUpRule({ notify }) {
  const saved = useResource(reportsApi.followUp, { interval: 0 });
  if (!saved.data) return null;
  return <RuleForm saved={saved.data} notify={notify} />;
}

function RuleForm({ saved, notify }) {
  const [inRow, setInRow] = useState(String(saved.absences_in_row));
  const [rate, setRate] = useState(String(saved.low_rate_percent));
  const { run, busy } = useAction(notify);
  return (
    <form
      className="panel"
      onSubmit={(e) => {
        e.preventDefault();
        run("rule", () => reportsApi.saveFollowUp({ absences_in_row: Number(inRow), low_rate_percent: Number(rate) }), { success: "Saved." });
      }}
    >
      <h2 className="panel__title">Follow-up list on Home</h2>
      <p className="muted">A child appears when either is true. Excused days, marked Other, don't count.</p>
      <div className="inline-form inline-form--fields">
        <Field label="Absent this many school days in a row">
          <input className="input" type="number" min="2" max="10" required value={inRow} onChange={(e) => setInRow(e.target.value)} />
        </Field>
        <Field label="Or attendance this quarter under (%)">
          <input className="input" type="number" min="1" max="99" required value={rate} onChange={(e) => setRate(e.target.value)} />
        </Field>
        <ActionButton type="submit" className="btn btn--primary" busy={busy === "rule"}>
          Save
        </ActionButton>
      </div>
    </form>
  );
}
