// One child's report for a range of dates: attendance, stars and points, progress, comments.
// Parents and staff see the same thing; `onUndo` adds "take back" buttons for staff entries.
import { useCallback, useState } from "react";
import { Download, Star, Undo2 } from "lucide-react";
import { progressApi } from "../api/endpoints";
import { useAction, useResource } from "../lib/hooks";
import { LEVELS, STARS_PER_POINT, formatDate, fullName, periodLabel, plural, schoolQuarters, schoolYear, toDay } from "../lib/domain";
import { cx } from "../lib/cx";
import { starReason } from "../lib/values";
import { ActionButton, ErrorState, Field, LoadingState } from "./ui";
import { ValueBadges, WeeklyStars } from "./Values";

const LINES_SHOWN = 5;

export default function StudentReport({ studentId, notify, version = 0, onUndo, title }) {
  const today = toDay(new Date());
  const ranges = [schoolYear(today), ...schoolQuarters(today)];
  const [index, setIndex] = useState(0);
  const { from, to } = ranges[index];
  // `version` changes when staff add something, so the report reloads.
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const fetcher = useCallback(() => progressApi.report(studentId, from, to), [studentId, from, to, version]);
  const report = useResource(fetcher, { interval: 0 });
  const { run, busy } = useAction(notify);
  const undo = onUndo && ((kind, id) => run(`undo-${kind}-${id}`, () => progressApi.undo(kind, id), { success: "Taken back.", after: onUndo }));

  return (
    <section className="panel report" aria-label="Student report">
      <div className="report__bar">
        <h2 className="panel__title">{title ?? (report.data ? fullName(report.data.student) : "Report")}</h2>
        <Field label="Dates" className="report__range">
          <select className="input input--sm" value={index} onChange={(e) => setIndex(Number(e.target.value))}>
            {ranges.map((r, i) => (
              <option key={r.label} value={i}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
        <ActionButton className="btn btn--ghost btn--sm" busy={busy === "pdf"} onClick={() => run("pdf", () => progressApi.reportPdf(studentId, from, to), { success: "The report was downloaded." })}>
          <Download size={16} aria-hidden="true" />
          Download PDF
        </ActionButton>
      </div>
      {report.loading ? (
        <LoadingState label="Loading the report…" />
      ) : !report.data ? (
        <ErrorState error={report.error} onRetry={report.reload} />
      ) : (
        <ReportBody r={report.data} undo={undo} busy={busy} />
      )}
    </section>
  );
}

// One class: how often they came, what they're working on, and what the teacher wrote.
function ClassReport({ c, comments }) {
  const a = c.attendance;
  const started = c.skills.some((s) => s.history.length > 0);
  return (
    <section className="class-report" aria-label={c.name}>
      <h3 className="report__heading">{c.name}</h3>
      <p className="muted">{[periodLabel(c.period), c.teacher].filter(Boolean).join(" · ")}</p>
      <p>
        {a.rate == null ? "No attendance yet" : `Attendance ${a.rate}%: ${a.on_time} on time, ${a.tardy} tardy, ${a.absent} absent`}
        {c.stars > 0 && ` · ${plural(c.stars, "star")}`}
      </p>
      {!started && c.comments.length === 0 && <p className="muted">No progress recorded yet.</p>}
      <ul className="rows">
        {started &&
          c.skills.map((s) => {
            const now = s.history.at(-1);
            return (
              <li key={s.name} className="rows__item skill-row">
                <div className="rows__main">
                  <p className="rows__title">{s.name}</p>
                  {s.history.length > 1 && <p className="muted">{`Was ${LEVELS[s.history[0].level]} on ${formatDate(s.history[0].created_at)}`}</p>}
                  {now?.note && <p>{now.note}</p>}
                </div>
                <LevelMeter level={now?.level ?? 0} wide />
              </li>
            );
          })}
        {c.comments.map(comments)}
      </ul>
    </section>
  );
}

// Newest first. Parents see one line per day, value and teacher; staff see each entry, to take one back.
function starsAndPrizes(r, each) {
  const lines = new Map();
  for (const s of r.stars) {
    const key = each ? s.id : [toDay(new Date(s.created_at)), s.reason, s.teacher, s.class_name].join("|");
    const line = lines.get(key);
    if (line) Object.assign(line, { stars: line.stars + s.stars, created_at: line.created_at > s.created_at ? line.created_at : s.created_at });
    else lines.set(key, { ...s, kind: "stars" });
  }
  return [...lines.values(), ...r.redemptions.map((x) => ({ ...x, kind: "redemptions" }))].sort((x, y) => y.created_at.localeCompare(x.created_at));
}

function ReportBody({ r, undo, busy }) {
  const [all, setAll] = useState(false);
  const list = starsAndPrizes(r, Boolean(undo));
  const { attendance: a, points: p, growth: g } = r;
  const Undo = ({ kind, entry }) =>
    undo && entry.can_undo ? (
      <ActionButton className="icon-btn" busy={busy === `undo-${kind}-${entry.id}`} onClick={() => undo(kind, entry.id)} aria-label="Take this back" title="Take this back">
        <Undo2 size={16} />
      </ActionButton>
    ) : null;

  const comments = (c) => (
    <li key={c.id} className="rows__item">
      <div className="rows__main">
        <p className="prewrap">{c.body}</p>
        <p className="muted">{[c.teacher, formatDate(c.created_at)].filter(Boolean).join(" · ")}</p>
      </div>
      <Undo kind="comments" entry={entries.get(c.id) ?? c} />
    </li>
  );
  const entries = new Map(r.comments.map((c) => [c.id, c]));
  const loose = r.comments.filter((c) => c.class_id == null);

  return (
    <>
      <dl className="facts">
        <Fact label="Attendance" value={a.rate == null ? "–" : `${a.rate}%`} note={`${a.on_time} on time, ${a.tardy} tardy, ${a.absent} absent`} progress={a.rate} />
        <Fact label="Stars this week" value={g.week} note={`${g.year} this school year`} />
        <Fact
          label="Points left"
          value={p.points_left}
          note={`${p.points_earned} earned, ${p.points_used} used. ${plural(STARS_PER_POINT - (p.stars % STARS_PER_POINT), "more star")} for the next one.`}
          progress={(100 * (p.stars % STARS_PER_POINT)) / STARS_PER_POINT}
          gold
        />
      </dl>

      <h3 className="report__heading">Growing in our values</h3>
      <p className="muted">{`${plural(r.stars_in_range, "star")} in these dates${g.other > 0 ? `, ${g.other} of them from before we used the values` : ""}.`}</p>
      <ValueBadges values={g.values} />
      <WeeklyStars weeks={g.weeks} />

      {r.classes.length === 0 && <p className="muted">Not in any class in these dates.</p>}
      {r.classes.map((c) => (
        <ClassReport key={c.id} c={c} comments={comments} />
      ))}
      {loose.length > 0 && (
        <>
          <h3 className="report__heading">Other comments</h3>
          <ul className="rows">{loose.map(comments)}</ul>
        </>
      )}

      <h3 className="report__heading">Stars and prizes</h3>
      <p className="muted">Every 5 stars make 1 point. Points can be exchanged for prizes in class.</p>
      <ul className="rows">
        {(all ? list : list.slice(0, LINES_SHOWN)).map((e) => (
          <li key={`${e.kind}-${e.id}`} className="rows__item">
            <div className="rows__main">
              <p className="rows__title">
                {e.kind === "stars" ? (
                  <>
                    <span className="stars" role="img" aria-label={plural(e.stars, "star")}>
                      {e.stars > 5 && e.stars}
                      {Array.from({ length: e.stars > 5 ? 1 : e.stars }, (_, i) => (
                        <Star key={i} size={16} fill="currentColor" aria-hidden="true" />
                      ))}
                    </span>{" "}
                    {starReason(e.reason)}
                  </>
                ) : (
                  `Prize: ${e.prize} (${plural(e.points, "point")} used)`
                )}
              </p>
              <p className="muted">{[e.teacher, e.class_name, formatDate(e.created_at)].filter(Boolean).join(" · ")}</p>
            </div>
            <Undo kind={e.kind} entry={e} />
          </li>
        ))}
      </ul>
      {list.length > LINES_SHOWN && (
        <button type="button" className="btn btn--link" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show the latest" : `Show all ${list.length}`}
        </button>
      )}
    </>
  );
}

function Fact({ label, value, note, progress, gold }) {
  return (
    <div className="facts__item">
      <dt>{label}</dt>
      <dd className="facts__value">{value}</dd>
      {progress != null && (
        <dd className={cx("bar", gold && "bar--gold")} aria-hidden="true">
          <i style={{ width: `${progress}%` }} />
        </dd>
      )}
      <dd className="muted">{note}</dd>
    </div>
  );
}

export function LevelMeter({ level, wide }) {
  return (
    <span className={cx("level", wide && "level--wide", level === 4 && "level--top")}>
      <span className="level__bar" aria-hidden="true">
        {[1, 2, 3, 4].map((n) => (
          <i key={n} className={n <= level ? "is-on" : undefined} />
        ))}
      </span>
      {level ? LEVELS[level] : "Not set"}
    </span>
  );
}
