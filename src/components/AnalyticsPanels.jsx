// The panels of the Reports page that look closer: report cards, learning, attendance by class, tuition
// ahead and families. Every count opens the names behind it.
import { useState } from "react";
import { reportsApi } from "../api/endpoints";
import { LEVELS, formatDay, periodLabel, plural, usd } from "../lib/domain";
import { useAction } from "../lib/hooks";
import DataTable from "./DataTable";
import { classColumn } from "./classColumn";
import { Field, Pill } from "./ui";

export function Section({ title, subtitle, empty, tools, children }) {
  return (
    <section className="panel" aria-label={title}>
      <div className="report__bar">
        <h2 className="panel__title">{title}</h2>
        {tools}
      </div>
      <p className="muted">{empty || subtitle}</p>
      {!empty && children}
    </section>
  );
}

// A count that opens the names behind it.
function Names({ names, label }) {
  if (names.length === 0) return null;
  return (
    <details className="names">
      <summary>{label}</summary>
      <ul>
        {names.map((n, i) => (
          <li key={i}>{n}</li>
        ))}
      </ul>
    </details>
  );
}

export function ReportCards({ first, notify }) {
  const [data, setData] = useState(first);
  const { run, busy } = useAction(notify);
  const pick = async (e) => {
    const next = await run("quarter", () => reportsApi.reportCards(Number(e.target.value)));
    if (next) setData(next);
  };
  const missing = (names, total) => (names.length === 0 ? <Pill tone="success">All {total}</Pill> : <Names names={names} label={`${names.length} of ${total} missing`} />);
  const ready = data.classes.filter((c) => c.skills > 0 && c.missing_levels.length + c.missing_comments.length === 0).length;
  return (
    <Section
      title="Report cards"
      subtitle={`${ready} of ${plural(data.classes.length, "class", "es")} ready. Ready means every student has a level for each skill this school year, and a comment from the quarter you choose.`}
      empty={data.classes.length === 0 && "No students in classes yet."}
      tools={
        <Field label="Quarter" className="report__range">
          <select className="input input--sm" value={data.number} disabled={busy === "quarter"} onChange={pick}>
            {data.quarters.map((q) => (
              <option key={q.number} value={q.number}>
                {q.label}
              </option>
            ))}
          </select>
        </Field>
      }
    >
      <DataTable
        label="Report cards"
        rows={data.classes}
        rowLabel={(r) => r.name}
        initialSort="name"
        columns={[
          classColumn,
          {
            key: "levels",
            label: "Levels",
            brief: true,
            value: (r) => (r.skills ? r.missing_levels.length / r.students : 2),
            render: (r) => (r.skills === 0 ? <Pill tone="warning">No skills added yet</Pill> : missing(r.missing_levels, r.students)),
          },
          { key: "comments", label: "Comments", value: (r) => r.missing_comments.length / r.students, render: (r) => missing(r.missing_comments, r.students) },
        ]}
      />
    </Section>
  );
}

const LEVEL_NAMES = Object.values(LEVELS);

// What parents ticked in the last four weeks. It's their word, and some forget to tick.
export function HomeworkTicks({ rows }) {
  return (
    <Section title="Homework at home" subtitle="Ticked by parents in the last 4 weeks. Some families practice and forget to tick it." empty={rows.length === 0 && "Appears once teachers write homework in the newsletter."}>
      <DataTable
        label="Homework at home"
        rows={rows}
        rowLabel={(r) => r.name}
        initialSort="name"
        columns={[
          classColumn,
          {
            key: "done",
            label: "Ticked",
            brief: true,
            value: (r) => r.done / (r.total || 1),
            render: (r) => (
              <>
                <strong>{r.total > 0 ? `${Math.round((100 * r.done) / r.total)}%` : "–"}</strong>
                <span className="table__sub">{`${r.done} of ${r.total}, ${plural(r.weeks, "week")}`}</span>
              </>
            ),
          },
          { key: "none", label: "No tick at all", value: (r) => r.none.length, render: (r) => (r.none.length > 0 ? <Names names={r.none} label={plural(r.none.length, "child", "ren")} /> : "None") },
        ]}
      />
    </Section>
  );
}

export function Learning({ rows }) {
  const total = (r) => r.counts.reduce((a, b) => a + b, r.unset.length);
  const strong = (r) => (r.counts[2] + r.counts[3]) / total(r);
  return (
    <Section title="Learning progress" subtitle="How many students are at each level now." empty={rows.length === 0 && "Appears once teachers add what their class works on, under Progress."}>
      <ul className="level-key" aria-hidden="true">
        {LEVEL_NAMES.map((name, i) => (
          <li key={name}>
            <i className={`step-${i + 1}`} />
            {name}
          </li>
        ))}
        <li>
          <i className="step-0" />
          Not set
        </li>
      </ul>
      <DataTable
        label="Learning progress"
        rows={rows}
        rowKey={(r) => r.skill_id}
        rowLabel={(r) => `${r.name}, ${r.skill}`}
        initialSort="name"
        columns={[
          {
            key: "name",
            label: "Class and skill",
            brief: true,
            value: (r) => `${r.name} ${r.skill}`,
            render: (r) => (
              <>
                <strong>{r.skill}</strong>
                <span className="learning__class">{[r.name, r.teacher].filter(Boolean).join(", ")}</span>
              </>
            ),
          },
          {
            key: "levels",
            label: "Levels",
            value: strong,
            render: (r) => {
              const parts = [...r.counts, r.unset.length].map((n, i) => ({ n, step: (i + 1) % 5, name: LEVEL_NAMES[i] ?? "Not set" })).filter((p) => p.n > 0);
              return (
                <span className="level-split" role="img" aria-label={parts.map((p) => `${p.name} ${p.n}`).join(", ")}>
                  {parts.map((p) => (
                    <i key={p.name} className={`step-${p.step}`} style={{ flexGrow: p.n }} title={`${p.name}: ${p.n}`}>
                      {p.n}
                    </i>
                  ))}
                </span>
              );
            },
          },
          { key: "unchanged", label: "Same level for 2 months", value: (r) => r.unchanged.length, render: (r) => <Names names={r.unchanged} label={plural(r.unchanged.length, "student")} /> },
          { key: "unset", label: "No level yet", value: (r) => r.unset.length, render: (r) => <Names names={r.unset} label={plural(r.unset.length, "student")} /> },
        ]}
      />
    </Section>
  );
}

const percent = (n) => (n == null ? "–" : `${n}%`);

function Change({ r }) {
  if (r.rate == null || r.last_rate == null) return null;
  const by = r.rate - r.last_rate;
  const text = by === 0 ? "Same" : `${by > 0 ? "Up" : "Down"} ${Math.abs(by)} points`;
  return r.slipping ? <Pill tone="warning">{text}</Pill> : text;
}

export function AttendanceByClass({ data }) {
  const columns = (first) => [
    first,
    { key: "rate", label: "This quarter", brief: true, value: (r) => r.rate ?? -1, render: (r) => percent(r.rate) },
    { key: "last", label: "Last quarter", value: (r) => r.last_rate ?? -1, render: (r) => percent(r.last_rate) },
    { key: "change", label: "Change", value: (r) => (r.rate ?? 0) - (r.last_rate ?? 0), render: (r) => <Change r={r} /> },
    { key: "days", label: "School days", value: (r) => r.days, render: (r) => r.days },
  ];
  return (
    <Section
      title="Attendance by class and period"
      subtitle={`${data.label}${data.last_label ? `, next to ${data.last_label}` : ""}. A drop of 5 points or more stands out once each quarter has 3 school days.`}
      empty={data.classes.length === 0 && "Appears after the first attendance is taken."}
    >
      <DataTable
        label="Attendance by period"
        rows={data.periods}
        rowKey={(r) => r.period}
        rowLabel={(r) => periodLabel(r.period)}
        initialSort="period"
        columns={columns({ key: "period", label: "Period", brief: true, value: (r) => r.period, render: (r) => <strong>{periodLabel(r.period)}</strong> })}
      />
      <DataTable
        label="Attendance by class"
        rows={data.classes}
        rowLabel={(r) => r.name}
        initialSort="name"
        columns={[
          ...columns(classColumn),
          { key: "low", label: `Under ${data.low_percent}%`, value: (r) => r.low.length, render: (r) => <Names names={r.low} label={plural(r.low.length, "student")} /> },
        ]}
      />
    </Section>
  );
}

export function TuitionAhead({ data }) {
  const total = (m) => m.monthly_cents + m.quarterly_cents;
  const facts = [
    [data.due_bills ? `${Math.round((100 * data.paid_on_time) / data.due_bills)}%` : "–", data.due_bills ? `of bills paid on time this school year (${data.paid_on_time} of ${data.due_bills})` : "paid on time. No bill has come due yet"],
    [usd(data.discount_cents), "in family discounts this school year"],
    [data.free_children, data.free_children === 1 ? "child is free now" : "children are free now"],
  ];
  return (
    <Section title="Tuition ahead" subtitle="What families will owe if enrollment, plans and fees stay as they are. Only you see this.">
      <dl className="facts">
        {facts.map(([value, label]) => (
          <div key={label} className="facts__item">
            <dd className="facts__value">{value}</dd>
            <dt>{label}</dt>
          </div>
        ))}
      </dl>
      <DataTable
        label="Tuition ahead"
        rows={data.months}
        rowKey={(m) => m.month}
        rowLabel={(m) => formatDay(m.month, { month: "long" })}
        initialSort="month"
        columns={[
          { key: "month", label: "Due in", brief: true, value: (m) => m.month, render: (m) => <strong>{formatDay(m.month, { month: "long", year: "numeric" })}</strong> },
          { key: "monthly", label: "Monthly", value: (m) => m.monthly_cents, render: (m) => usd(m.monthly_cents) },
          { key: "quarterly", label: "Quarterly", value: (m) => m.quarterly_cents, render: (m) => usd(m.quarterly_cents) },
          { key: "total", label: "Total", brief: true, value: total, render: (m) => <strong>{usd(total(m))}</strong> },
          { key: "paid", label: "Paid already", value: (m) => m.paid_cents, render: (m) => usd(m.paid_cents) },
        ]}
      />
    </Section>
  );
}

export function Families({ data }) {
  const groups = [
    ["Invited, but haven't signed up", data.not_signed_up],
    ["Signed up, but no child added", data.no_child],
    ["Children who aren't in any class", data.no_class],
    ["Children in class without a parent account", data.no_account],
  ];
  return (
    <>
      <Section title="Getting families set up" subtitle={`${plural(data.parents, "parent account")} in the app. Parents who aren't set up miss emails about their children.`}>
        <ul className="rows">
          {groups.map(([label, names]) => (
            <li key={label} className="rows__item">
              <div className="rows__main">{label}</div>
              {names.length === 0 ? <Pill tone="success">None</Pill> : <Names names={names} label={String(names.length)} />}
            </li>
          ))}
        </ul>
      </Section>
      {data.feedback && (
        <Section title="Feedback by topic" subtitle="This school year. Read and answer it under Messages, Feedback." empty={data.feedback.length === 0 && "No feedback yet. Parents can send it from Messages or the chat."}>
          <DataTable
            label="Feedback by topic"
            rows={data.feedback}
            rowKey={(t) => t.topic}
            rowLabel={(t) => t.topic}
            columns={[
              { key: "topic", label: "Topic", brief: true, value: (t) => t.topic, render: (t) => <strong>{t.topic}</strong> },
              { key: "count", label: "Messages", brief: true, value: (t) => t.count, render: (t) => t.count },
              { key: "waiting", label: "Not answered", value: (t) => t.waiting, render: (t) => (t.waiting ? <Pill tone="warning">{t.waiting}</Pill> : "None") },
            ]}
          />
        </Section>
      )}
    </>
  );
}
