// The Principal's and Management's charts on Home: attendance, tuition (Principal only), class sizes.
import { useState } from "react";
import { insightsApi } from "../api/endpoints";
import { useResource } from "../lib/hooks";
import { formatDay, periodLabel, plural, usd } from "../lib/domain";
import { BarList, ChartNumbers, ColumnChart, Legend } from "./Charts";

const FIRST_CLASSES = 6;
const dollars = (cents) => `$${Math.round(cents / 100).toLocaleString("en-US")}`;

// A round top for the axis: 230 -> 300, 1,730 -> 2,000.
function roundUp(value) {
  const step = 10 ** Math.floor(Math.log10(value));
  return [1, 1.5, 2, 3, 4, 5, 8, 10].map((m) => m * step).find((m) => m >= value);
}

export default function Insights() {
  const res = useResource(insightsApi.get, { interval: 120000 });
  if (!res.data) return null;
  const { attendance, classes, tuition } = res.data;
  return (
    <div className="charts home-grid__wide">
      <AttendanceChart days={attendance} />
      {tuition && <TuitionChart months={tuition} />}
      <ClassSizes classes={classes} />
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
