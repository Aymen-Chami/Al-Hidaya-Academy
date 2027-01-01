// The top of a parent's Home: a card per child, and a small celebration when something good is new.
import { useEffect, useState } from "react";
import { CalendarX, ChevronRight, Star, X } from "lucide-react";
import { AttendancePill, Pill } from "./ui";
import { ValueBadges } from "./Values";
import { LEVELS, formatDay, fullName, plural } from "../lib/domain";

const COLORS = 4; // see .kid-card in screens.css

export default function ChildCards({ students, attendance, reports, homework, navigate }) {
  return (
    <section className="home-grid__wide" aria-labelledby="kids-title">
      <div className="home-head kid-cards__head">
        <h2 id="kids-title" className="panel__title">
          My children
        </h2>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => navigate("absences")}>
          <CalendarX size={15} aria-hidden="true" />
          Report an absence
        </button>
      </div>
      <ul className="kid-cards">
        {students.map((s, i) => (
          <ChildCard
            key={s.id}
            student={s}
            color={i % COLORS}
            latest={attendance?.find((a) => a.student_id === s.id)?.records[0]}
            report={reports?.[s.id]}
            homework={homework?.filter((h) => h.student_id === s.id)}
            navigate={navigate}
          />
        ))}
      </ul>
    </section>
  );
}

function ChildCard({ student: s, color, latest, report, homework, navigate }) {
  const classes = s.enrollments.filter((e) => e.status === "approved");
  const pending = s.enrollments.filter((e) => e.status === "pending").length;
  const left = homework?.filter((h) => !h.done).length ?? 0;
  const skill = latestSkill(report);
  return (
    <li className="kid-card" data-color={color}>
      <div className="kid-card__top">
        <span className="kid-card__avatar" aria-hidden="true">
          {s.first_name[0]}
          {s.last_name[0]}
        </span>
        <div className="kid-card__name">
          <h3>
            <button type="button" className="kid-card__link" aria-label={`${fullName(s)}, open profile`} onClick={() => navigate(`my-progress?child=${s.id}`)}>
              {s.first_name}
            </button>
          </h3>
          <p>{classes.length > 0 ? classes.map((e) => e.class_name).join(", ") : pending > 0 ? "Waiting for approval" : "No classes yet"}</p>
        </div>
        <ChevronRight size={20} aria-hidden="true" />
      </div>
      <dl className="kid-card__facts">
        <div>
          <dt>Stars</dt>
          <dd className="kid-card__stars">
            <Star size={18} aria-hidden="true" />
            {report ? report.growth.year : "–"}
            {report?.growth.week > 0 && <span className="kid-card__new">+{report.growth.week} this week</span>}
          </dd>
        </div>
        <div>
          <dt>Attendance</dt>
          <dd>{report?.attendance.rate == null ? "–" : `${report.attendance.rate}%`}</dd>
        </div>
        <div>
          <dt>Homework</dt>
          <dd>{!homework?.length ? "–" : left > 0 ? `${left} to do` : "Done"}</dd>
        </div>
      </dl>
      {report?.growth.year > 0 && <ValueBadges values={report.growth.values} compact />}
      {(latest || skill || (pending > 0 && classes.length > 0)) && (
        <p className="kid-card__line">
          {latest && (
            <span>
              {formatDay(latest.day, { month: "short", day: "numeric" })} <AttendancePill status={latest.status} />
            </span>
          )}
          {skill && (
            <span>
              {skill.name} <Pill tone="info">{LEVELS[skill.level]}</Pill>
            </span>
          )}
          {pending > 0 && classes.length > 0 && <Pill tone="warning">{plural(pending, "class", "es")} pending</Pill>}
        </p>
      )}
    </li>
  );
}

const levelsOf = (report) => report.skills.map((k) => ({ key: `${k.class_name}|${k.name}`, name: k.name, ...k.history.at(-1) }));

function latestSkill(report) {
  if (!report?.skills.length) return null;
  return levelsOf(report).reduce((a, b) => (b.created_at > a.created_at ? b : a));
}

// What this browser has already shown, per child. Without storage there's simply no celebration.
const seenKey = (id) => `seen-progress-${id}`;
function readSeen(id) {
  try {
    return JSON.parse(localStorage.getItem(seenKey(id)));
  } catch {
    return null;
  }
}
function writeSeen(id, value) {
  try {
    localStorage.setItem(seenKey(id), JSON.stringify(value));
  } catch {
    // Private browsing, or storage is full.
  }
}

/** New stars and higher levels since this parent last looked. The first visit only takes note. */
export function Celebration({ students, reports, navigate }) {
  const [news, setNews] = useState([]);
  useEffect(() => {
    if (!reports) return;
    const found = [];
    for (const s of students) {
      const report = reports[s.id];
      if (!report) continue;
      const levels = levelsOf(report);
      const seen = readSeen(s.id);
      if (seen) {
        const parts = [
          report.points.stars > seen.stars && `earned ${plural(report.points.stars - seen.stars, "new star")}`,
          ...levels.filter((l) => l.level > (seen.levels[l.key] ?? l.level)).map((l) => `reached “${LEVELS[l.level]}” in ${l.name}`),
        ].filter(Boolean);
        if (parts.length > 0) found.push({ id: s.id, text: `${s.first_name} ${parts.join(" and ")}!` });
      }
      writeSeen(s.id, { stars: report.points.stars, levels: Object.fromEntries(levels.map((l) => [l.key, l.level])) });
    }
    // Comparing with what this browser stored can only happen here, once the reports are in.
    // oxlint-disable-next-line react/set-state-in-effect
    if (found.length > 0) setNews((old) => [...old.filter((o) => !found.some((n) => n.id === o.id)), ...found]);
  }, [students, reports]);

  if (news.length === 0) return null;
  return (
    <section className="celebration home-grid__wide" role="status">
      <span className="celebration__stars" aria-hidden="true">
        {[0, 1, 2, 3, 4].map((n) => (
          <Star key={n} size={n === 2 ? 34 : 18} />
        ))}
      </span>
      <div className="celebration__text">
        {news.map((n) => (
          <p key={n.id}>
            {n.text}{" "}
            <button type="button" className="btn btn--link" onClick={() => navigate(`my-progress?child=${n.id}`)}>
              See why
            </button>
          </p>
        ))}
      </div>
      <button type="button" className="icon-btn" aria-label="Close" onClick={() => setNews([])}>
        <X size={18} aria-hidden="true" />
      </button>
    </section>
  );
}
