// Slower-moving numbers for the Principal and Management. What needs doing today is on Home.
import { useState } from "react";
import { ChartColumn, Download } from "lucide-react";
import { reportsApi } from "../api/endpoints";
import { isPrincipal, useAuth } from "../auth/context";
import { AttendanceByClass, Families, Learning, ReportCards, Section, TuitionAhead } from "../components/AnalyticsPanels";
import { classColumn } from "../components/classColumn";
import DataTable from "../components/DataTable";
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
        {tab === "teachers" && teachers && <Teachers rows={teachers} />}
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

function Teachers({ rows }) {
  const done = (a, b) => (b === 0 ? null : a === b ? <Pill tone="success">All</Pill> : `${a} of ${b}`);
  return (
    <Section title="Teacher follow-through" subtitle="The last 4 school days. Only you see this. It's for a friendly reminder, not a ranking." empty={rows.length === 0 && "Appears once teachers have classes with students."}>
      <DataTable
        label="Teacher follow-through"
        rows={rows}
        rowLabel={(r) => r.name}
        initialSort="name"
        columns={[
          { key: "name", label: "Teacher", brief: true, value: (r) => r.name, render: (r) => <strong>{r.name}</strong> },
          { key: "attendance", label: "Attendance taken", value: (r) => r.attendance_done / (r.attendance_due || 1), render: (r) => done(r.attendance_done, r.attendance_due) },
          { key: "newsletters", label: "Newsletters", value: (r) => r.newsletters_done / (r.newsletters_due || 1), render: (r) => done(r.newsletters_done, r.newsletters_due) },
          { key: "reply", label: "Usually answers in", value: (r) => r.typical_hours ?? 1e9, render: (r) => r.typical_hours != null && formatHours(r.typical_hours) },
          { key: "waiting", label: "Parents waiting", brief: true, value: (r) => r.waiting, render: (r) => (r.waiting > 0 ? <Pill tone="warning">{r.waiting} waiting</Pill> : "None") },
        ]}
      />
    </Section>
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
