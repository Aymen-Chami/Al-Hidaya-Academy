// Who uses the portal and how often, for the Principal. Visits are counted from when the app is opened.
import { useState } from "react";
import { reportsApi } from "../api/endpoints";
import { formatDate, formatDay, fullName, plural } from "../lib/domain";
import { useAction, useResource } from "../lib/hooks";
import { Section } from "./AnalyticsPanels";
import { ChartNumbers, ColumnChart } from "./Charts";
import DataTable from "./DataTable";
import { ErrorState, LoadingState, Pill, SearchField, Segmented } from "./ui";

const GROUPS = [
  { value: "teacher", label: "Teachers", roles: ["teacher"] },
  { value: "family", label: "Parents", roles: ["family"] },
  { value: "staff", label: "Staff", roles: ["management", "principal"] },
];
const QUIET_DAYS = 14;

// Days in the last 30: a parent who looks every Sunday comes about 4 times.
function often(p) {
  if (!p.last_at) return <Pill tone="danger">Not yet</Pill>;
  if (p.days >= 8) return <Pill tone="success">Often</Pill>;
  if (p.days >= 3) return <Pill tone="info">About weekly</Pill>;
  if (p.days >= 1) return <Pill tone="warning">Rarely</Pill>;
  return <Pill tone="danger">Not in 30 days</Pill>;
}

const REMINDERS = [
  { value: "0", label: "Off" },
  { value: "7", label: "Every week" },
  { value: "14", label: "Every 2 weeks" },
];

// A kind email to parents who stay away. It starts only when the Principal turns it on.
function MissYou({ days, notify, reload }) {
  const { run, busy } = useAction(notify);
  const save = (value) => run("miss-you", () => reportsApi.savePortalUse(Number(value) || null), { success: value === "0" ? "No reminders will be sent." : "Saved. The next ones go out on Thursday evening.", after: reload });
  return (
    <div className="miss-you section-gap">
      <h3 className="rows__title">“We miss you” email to parents</h3>
      <p className="muted">For parents with a child in class who haven't opened the portal for that long. It goes out on Thursday evening, three times at most until they come back, and never during a school break. Every 2 weeks is a good start: families already get the newsletter email each Tuesday.</p>
      <Segmented label="We miss you email" options={REMINDERS} value={String(days ?? 0)} onChange={busy ? () => {} : save} />
      <details className="names section-gap--sm">
        <summary>What it says</summary>
        <p>It has been a while since we saw you on the school portal, and we miss you!</p>
        <p>Then the stars their children earned since the last visit, what else they can see, and a button that opens the portal. Parents who have never come get a warm invitation instead.</p>
      </details>
    </div>
  );
}

export default function PortalUse({ notify }) {
  const res = useResource(reportsApi.portalUse, { interval: 120000 });
  const [group, setGroup] = useState("teacher");
  const [query, setQuery] = useState("");
  const [quiet, setQuiet] = useState(false);
  const [now] = useState(() => Date.now());
  if (res.loading) return <LoadingState label="Loading who uses the portal…" />;
  if (!res.data) return <ErrorState error={res.error} onRetry={res.reload} />;
  const { roles, label } = GROUPS.find((g) => g.value === group);
  const people = res.data.people.filter((p) => roles.includes(p.role));
  const isQuiet = (p) => !p.last_at || now - new Date(p.last_at) > QUIET_DAYS * 86400000;
  const active = people.filter((p) => p.days > 0).length;
  const silent = people.filter(isQuiet).length;
  const q = query.trim().toLowerCase();
  const shown = people.filter((p) => (!quiet || isQuiet(p)) && (!q || fullName(p).toLowerCase().includes(q)));
  const weeks = [...new Set(res.data.weeks.map((w) => w.sunday))].map((sunday) => ({ sunday, people: res.data.weeks.filter((w) => w.sunday === sunday && roles.includes(w.role)).reduce((n, w) => n + w.people, 0) }));
  const max = Math.max(4, Math.ceil(Math.max(0, ...weeks.map((w) => w.people)) / 2) * 2);
  const day = (w) => formatDay(w.sunday, { month: "short", day: "numeric" });

  return (
    <Section title="Who uses the portal" subtitle={`Only the Principal sees this. It counts when someone opens the portal, not what they do in it.${res.data.since ? ` Counting started on ${formatDay(res.data.since, { month: "long", day: "numeric", year: "numeric" })}.` : ""}`}>
      <div className="page-tabs section-gap--sm">
        <Segmented label="Group" options={GROUPS.map(({ value, label }) => ({ value, label }))} value={group} onChange={setGroup} />
      </div>
      <dl className="facts">
        <div className="facts__item">
          <dt>Used it in the last 30 days</dt>
          <dd className="facts__value">
            {active} of {people.length}
          </dd>
        </div>
        <div className="facts__item">
          <dt>Not seen for {QUIET_DAYS} days or more</dt>
          <dd className="facts__value">{silent}</dd>
        </div>
      </dl>
      {group === "family" && <MissYou days={res.data.miss_you_days} notify={notify} reload={res.reload} />}
      {weeks.length > 1 && (
        <div className="weekly-stars">
          <h3 className="report__heading">{label} using it each week</h3>
          <ColumnChart
            label={`${label} using the portal each week`}
            ticks={[0, max / 2, max]}
            formatTick={String}
            columns={weeks.map((w, i) => ({ key: w.sunday, label: day(w), cap: i === weeks.length - 1 && w.people > 0 ? String(w.people) : null, parts: [{ size: w.people, tone: "main" }], tip: [[w.people, `of ${people.length}`]] }))}
          />
          <ChartNumbers head={["Week of", "People"]} rows={weeks.map((w) => [day(w), w.people])} />
        </div>
      )}
      <div className="inline-form section-gap--sm">
        <SearchField id="portal-search" query={query} setQuery={setQuery} label="Find a person" placeholder="Name" />
        <label className="check-line">
          <input type="checkbox" checked={quiet} onChange={(e) => setQuiet(e.target.checked)} />
          Only those not seen for {QUIET_DAYS} days
        </label>
      </div>
      {shown.length === 0 ? (
        <p className="muted">Nobody matches.</p>
      ) : (
        <DataTable
          label={`${label} and the portal`}
          rows={shown}
          rowLabel={fullName}
          initialSort="name"
          columns={[
            { key: "name", label: "Name", brief: true, value: (p) => fullName(p), render: (p) => <strong>{fullName(p)}</strong> },
            { key: "often", label: "How often", brief: true, value: (p) => (p.last_at ? p.days : -1), render: often },
            { key: "last", label: "Last visit", value: (p) => p.last_at ?? "", render: (p) =>
                (p.last_at || p.reminded) && (
                  <>
                    {p.last_at ? formatDate(p.last_at) : "Never"}
                    {p.reminded && <span className="table__sub">Emailed {formatDay(p.reminded, { month: "short", day: "numeric" })}</span>}
                  </>
                ),
            },
            { key: "days", label: "Last 30 days", value: (p) => p.days, render: (p) => p.last_at && `${plural(p.visits, "visit")} on ${plural(p.days, "day")}` },
          ]}
        />
      )}
    </Section>
  );
}
