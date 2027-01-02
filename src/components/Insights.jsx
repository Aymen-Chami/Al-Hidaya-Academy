// The Principal's and Management's numbers and charts on Home. Tuition is for the Principal only.
import { useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { insightsApi } from "../api/endpoints";
import { useAction, useResource } from "../lib/hooks";
import { cx } from "../lib/cx";
import { formatDate, formatDay, fullName, periodLabel, plural, usd } from "../lib/domain";
import { BarList, ChartNumbers, ColumnChart, Legend } from "./Charts";
import { ActionButton } from "./ui";

const FIRST_CLASSES = 6;
const dollars = (cents) => `$${Math.round(cents / 100).toLocaleString("en-US")}`;

// A round top for the axis: 230 -> 300, 1,730 -> 2,000.
function roundUp(value) {
  const step = 10 ** Math.floor(Math.log10(value));
  return [1, 1.5, 2, 3, 4, 5, 8, 10].map((m) => m * step).find((m) => m >= value);
}

export default function Insights({ notify }) {
  const res = useResource(insightsApi.get, { interval: 120000 });
  if (!res.data) return null;
  const { attendance, classes, tuition } = res.data;
  return (
    <>
      <StatCards data={res.data} notify={notify} reload={res.reload} />
      <div className="charts home-grid__wide">
        <AttendanceChart days={attendance} />
        {tuition && <TuitionChart months={tuition} />}
        <ClassSizes classes={classes} />
      </div>
    </>
  );
}

// One number each; a card with names behind it opens the list.
function StatCards({ notify, reload, data: { follow_up: followUp, followed_up: followedUp, latest_day: latest, missing_safety: missing, quarter_tuition: q } }) {
  const [open, setOpen] = useState(null);
  const toggle = (key) => setOpen((o) => (o === key ? null : key));
  const change = latest?.usual != null ? latest.came - latest.usual : null;
  const usual = change === null ? "" : change === 0 ? ", the same as usual" : `, ${Math.abs(change)} ${change > 0 ? "more" : "fewer"} than usual`;
  return (
    <section className="home-grid__wide" aria-label="At a glance">
      <div className="glance">
        <Stat value={followUp.length} label={followUp.length === 1 ? "child to follow up on" : "children to follow up on"} warn={followUp.length > 0} open={open === "follow"} onOpen={followUp.length + followedUp.length > 0 ? () => toggle("follow") : null} />
        {latest && <Stat value={`${latest.came} of ${latest.expected}`} label={`came on ${formatDay(latest.day, { month: "short", day: "numeric" })}${usual}`} />}
        {q && (
          <Stat
            value={q.billed_cents > 0 ? `${Math.round((100 * q.paid_cents) / q.billed_cents)}%` : usd(q.owed_cents)}
            label={q.billed_cents > 0 ? `of this quarter's tuition collected. ${usd(q.owed_cents)} is past due${q.late_cents > 0 ? `, ${usd(q.late_cents)} by over 30 days` : ""}` : "past due. Nothing billed this quarter yet"}
            warn={q.late_cents > 0}
            open={open === "late"}
            onOpen={q.late_families.length > 0 ? () => toggle("late") : null}
          />
        )}
        <Stat value={missing.length} label={missing.length === 1 ? "child without safety information" : "children without safety information"} warn={missing.length > 0} open={open === "safety"} onOpen={missing.length > 0 ? () => toggle("safety") : null} />
      </div>
      {open === "follow" && <FollowUps {...{ followUp, followedUp, notify, reload }} />}
      {open === "safety" && <People title="Ask these parents for an emergency contact and allergies" people={missing} />}
      {open === "late" && (
        <div className="panel glance__list">
          <h2 className="panel__title">Over 30 days late</h2>
          <p className="section-gap--sm">{q.late_families.join(", ")}</p>
        </div>
      )}
    </section>
  );
}

// "Done" takes a child off the list until they're absent again. What was done lately can be undone.
function FollowUps({ followUp, followedUp, notify, reload }) {
  const [noting, setNoting] = useState(null);
  const [note, setNote] = useState("");
  const { run, busy } = useAction(notify);
  const finish = (c) =>
    run(`done-${c.student_id}`, () => insightsApi.followedUp(c.student_id, note.trim()), {
      success: `${c.first_name} is off the list until the next absence.`,
      after: () => (setNoting(null), setNote(""), reload()),
    });
  return (
    <>
      {followUp.length > 0 && (
        <People
          title="Follow up with these families"
          people={followUp}
          why={followUpReason}
          action={(c) =>
            noting !== c.student_id && (
              <button type="button" className="btn btn--ghost btn--sm" aria-label={`Done with ${fullName(c)}`} onClick={() => (setNoting(c.student_id), setNote(""))}>
                <Check size={15} aria-hidden="true" />
                Done
              </button>
            )
          }
          below={(c) =>
            noting === c.student_id && (
              <form
                className="rows__form inline-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  finish(c);
                }}
              >
                <input className="input" autoFocus maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} aria-label={`Note about ${fullName(c)}`} placeholder="What did they say? (optional)" />
                <ActionButton type="submit" className="btn btn--primary" busy={busy === `done-${c.student_id}`}>
                  Mark as done
                </ActionButton>
                <button type="button" className="btn btn--ghost" onClick={() => setNoting(null)}>
                  Cancel
                </button>
              </form>
            )
          }
        />
      )}
      {followedUp.length > 0 && (
        <div className="panel glance__list">
          <h2 className="panel__title">Done in the last 30 days</h2>
          <p className="muted">A child comes back to the list after a new absence.</p>
          <ul className="rows">
            {followedUp.map((c) => (
              <li key={c.student_id} className="rows__item">
                <div className="rows__main">
                  <p className="rows__title">{fullName(c)}</p>
                  {c.note && <p>{c.note}</p>}
                  <p className="muted">{[c.by, formatDate(c.done_at)].filter(Boolean).join(" · ")}</p>
                </div>
                <ActionButton className="btn btn--ghost btn--sm" busy={busy === `undo-${c.student_id}`} onClick={() => run(`undo-${c.student_id}`, () => insightsApi.reopen(c.student_id), { after: reload })}>
                  Undo
                </ActionButton>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function followUpReason(c) {
  const parts = [];
  if (c.absences_in_row > 1) parts.push(`absent ${c.absences_in_row} school days in a row`);
  if (c.rate !== null) parts.push(`${c.rate}% attendance this quarter`);
  return parts.join(", ");
}

function Stat({ value, label, warn, open, onOpen }) {
  const body = (
    <>
      <span className={cx("glance__value", warn && "glance__value--warn")}>{value}</span>
      <span className="glance__label">{label}</span>
    </>
  );
  if (!onOpen) return <div className="glance__card">{body}</div>;
  return (
    <button type="button" className={cx("glance__card", open && "is-open")} aria-expanded={open} onClick={onOpen}>
      {body}
      <ChevronDown className="glance__chevron" size={18} aria-hidden="true" />
    </button>
  );
}

function People({ title, people, why, action, below }) {
  return (
    <div className="panel glance__list">
      <h2 className="panel__title">{title}</h2>
      <ul className="rows">
        {people.map((c) => (
          <li key={c.student_id} className="rows__item rows__item--wrap">
            <div className="rows__main">
              <p className="rows__title">{fullName(c)}</p>
              {why && <p className="muted">{why(c)}</p>}
            </div>
            <p className="muted">
              {c.parent ? (
                <>
                  {c.parent} · {c.phone ? <a href={`tel:${c.phone}`}>{c.phone}</a> : <a href={`mailto:${c.email}`}>{c.email}</a>}
                </>
              ) : (
                "No parent account yet"
              )}
            </p>
            {action?.(c)}
            {below?.(c)}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Card({ title, subtitle, children }) {
  return (
    <section className="panel chart-card" aria-label={title}>
      <h2 className="panel__title">{title}</h2>
      <p className="muted">{subtitle}</p>
      {children}
    </section>
  );
}

function AttendanceChart({ days }) {
  if (days.length === 0) return <Card title="Attendance over time" subtitle="Appears after the first attendance is taken." />;
  const rate = (d) => Math.round((100 * (d.on_time + d.tardy)) / (d.on_time + d.tardy + d.absent));
  const name = (d) => formatDay(d.day, { month: "short", day: "numeric" });
  return (
    <Card title="Attendance over time" subtitle="Share of children who came, on time or tardy">
      <ColumnChart
        label="Attendance over time"
        ticks={[0, 50, 100]}
        formatTick={(t) => `${t}%`}
        columns={days.map((d, i) => ({
          key: d.day,
          label: name(d),
          cap: i === days.length - 1 ? `${rate(d)}%` : null,
          parts: [{ size: rate(d), tone: "main" }],
          tip: [
            [`${rate(d)}%`, "came"],
            [d.on_time, "on time"],
            [d.tardy, "tardy"],
            [d.absent, "absent"],
          ],
        }))}
      />
      <ChartNumbers head={["Day", "Came", "On time", "Tardy", "Absent"]} rows={days.map((d) => [name(d), `${rate(d)}%`, d.on_time, d.tardy, d.absent])} />
    </Card>
  );
}

function TuitionChart({ months }) {
  const billed = months.reduce((n, m) => n + m.billed_cents, 0);
  const paid = months.reduce((n, m) => n + m.paid_cents, 0);
  if (billed === 0) return <Card title="Tuition this school year" subtitle="Appears once families are billed." />;
  const top = roundUp(Math.max(...months.map((m) => m.billed_cents)));
  const name = (m) => formatDay(m.month, { month: "short" });
  return (
    <Card title="Tuition this school year" subtitle={`${usd(paid)} paid of ${usd(billed)} billed, by the month it's due`}>
      <Legend
        items={[
          ["Paid", "main"],
          ["Still owed", "rest"],
        ]}
      />
      <ColumnChart
        label="Tuition by month"
        ticks={[0, top / 2, top]}
        formatTick={dollars}
        columns={months.map((m) => ({
          key: m.month,
          label: name(m),
          parts: [
            { size: m.paid_cents, tone: "main" },
            { size: m.billed_cents - m.paid_cents, tone: "rest" },
          ],
          tip: [
            [usd(m.paid_cents), "paid", "main"],
            [usd(m.billed_cents - m.paid_cents), "still owed", "rest"],
          ],
        }))}
      />
      <ChartNumbers head={["Due in", "Billed", "Paid", "Still owed"]} rows={months.map((m) => [name(m), usd(m.billed_cents), usd(m.paid_cents), usd(m.billed_cents - m.paid_cents)])} />
    </Card>
  );
}

function ClassSizes({ classes }) {
  const [all, setAll] = useState(false);
  if (classes.length === 0) return <Card title="Students per class" subtitle="Appears once children are signed up." />;
  const shown = all ? classes : classes.slice(0, FIRST_CLASSES);
  return (
    <Card title="Students per class" subtitle="Approved and pending children">
      <BarList
        label="Students per class"
        rows={shown.map((c) => ({
          key: c.id,
          label: c.name,
          sub: [periodLabel(c.period), c.teacher].filter(Boolean).join(" · "),
          value: c.students,
          tip: `${plural(c.students, "student")}, ${c.capacity} seats`,
        }))}
      />
      {classes.length > FIRST_CLASSES && (
        <button type="button" className="btn btn--link section-gap--sm" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `Show all ${classes.length} classes`}
        </button>
      )}
    </Card>
  );
}
