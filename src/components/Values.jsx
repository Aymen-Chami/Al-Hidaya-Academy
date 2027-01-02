// Stars for the school's values: how teachers give them, and how the report card shows them.
import { useState } from "react";
import { House, Star, Undo2 } from "lucide-react";
import { progressApi } from "../api/endpoints";
import { cx } from "../lib/cx";
import { formatDay, fullName, plural, shortNames } from "../lib/domain";
import { VALUES } from "../lib/values";
import { ChartNumbers, ColumnChart } from "./Charts";
import { ActionButton } from "./ui";

const WEEKS_SHOWN = 12;

function ValuePicker({ value, onChange }) {
  return (
    <div className="value-picker" role="radiogroup" aria-label="Value">
      {VALUES.map((v) => (
        <button key={v.value} type="button" role="radio" aria-checked={value === v.value} className={cx("value-picker__item", value === v.value && "is-on")} onClick={() => onChange(v.value)}>
          <img src={v.image} alt="" />
          <span>{v.label}</span>
        </button>
      ))}
    </div>
  );
}

/** For use during class: choose a value, then tap each child who showed it. Every tap is one star. */
export function StarBoard({ classId, students, notify, reload }) {
  const [value, setValue] = useState(null);
  const [given, setGiven] = useState([]); // since the page was opened, to show and undo: [{ key, value, students, ids }]
  const [busy, setBusy] = useState(false);
  const chosen = VALUES.find((v) => v.value === value);
  const last = given.at(-1);
  const short = shortNames(students);
  const now = (id) => given.filter((g) => g.value === value && g.students.includes(id)).length;

  const give = async (ids) => {
    const entry = { key: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`, value, students: ids, ids: null };
    setGiven((g) => [...g, entry]); // shown at once; the next child can be tapped right away
    try {
      const saved = await progressApi.giveClassStars(classId, ids, 1, value);
      setGiven((g) => g.map((x) => (x.key === entry.key ? { ...x, ids: saved.ids } : x)));
    } catch (e) {
      setGiven((g) => g.filter((x) => x.key !== entry.key));
      notify(e.message || "That star wasn't saved. Please try again.", "error");
    }
    reload();
  };
  const undo = async () => {
    setBusy(true);
    try {
      await Promise.all(last.ids.map((id) => progressApi.undo("stars", id)));
      setGiven((g) => g.filter((x) => x.key !== last.key));
    } catch (e) {
      notify(e.message || "That couldn't be taken back.", "error");
    }
    setBusy(false);
    reload();
  };
  const name = (id) => students.find((s) => s.student_id === id)?.first_name;
  const text = last && `1 star to ${last.students.length > 1 ? plural(last.students.length, "student") : name(last.students[0])} for “${VALUES.find((v) => v.value === last.value).label}”.`;

  return (
    <section className="panel section-gap star-board" aria-labelledby="stars-title">
      <h2 id="stars-title" className="panel__title">
        Give stars for our values
      </h2>
      <p className="panel__subtitle">{chosen ? `Tap each student who showed “${chosen.label}”. Every tap gives 1 star.` : "Choose the value you saw in class, then tap the students."}</p>
      {/* On a phone this stays at the top while the names scroll, so Undo is always there. */}
      <div className="star-board__bar">
        <ValuePicker value={value} onChange={setValue} />
        {chosen && <p className="star-board__chosen">{chosen.label}</p>}
        <p className="star-board__last" role="status">
          {last && (
            <>
              {text}
              <ActionButton className="btn btn--ghost btn--sm" busy={busy} disabled={!last.ids} onClick={undo}>
                <Undo2 size={15} aria-hidden="true" />
                Undo
              </ActionButton>
            </>
          )}
        </p>
      </div>
      {chosen && (
        <div className="star-board__names">
          <button type="button" className="star-board__name star-board__name--all" onClick={() => give(students.map((s) => s.student_id))}>
            Whole class
          </button>
          {students.map((s) => (
            <button key={s.student_id} type="button" className={cx("star-board__name", now(s.student_id) > 0 && "is-on")} aria-label={`1 star to ${fullName(s)}`} onClick={() => give([s.student_id])}>
              <span className="name-full">{fullName(s)}</span>
              <span className="name-short">{short.get(s.student_id)}</span>
              {now(s.student_id) > 0 && (
                <span className="star-board__count">
                  +{now(s.student_id)}
                  <Star size={14} fill="currentColor" aria-hidden="true" />
                </span>
              )}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

/** The six badges with a child's stars. Faded until the first one. */
export function ValueBadges({ values, compact }) {
  return (
    <ul className={cx("badges", compact && "badges--compact")} aria-label="Stars for each value">
      {VALUES.map((v) => {
        const got = values.find((x) => x.value === v.value);
        const stars = compact ? got.year : got.stars;
        return (
          <li key={v.value} className={cx(stars === 0 && "is-empty")}>
            <img src={v.image} alt="" />
            {!compact && <span className="badges__name">{v.label}</span>}
            <span className="badges__stars">
              <Star size={compact ? 12 : 16} aria-hidden="true" />
              {stars}
              <span className="sr-only">{`${stars === 1 ? "star" : "stars"}${compact ? ` for ${v.label}` : ""}`}</span>
            </span>
            {!compact && got.home > 0 && (
              <span className="badges__home">
                <House size={13} aria-hidden="true" />
                {got.home} at home
              </span>
            )}
            {!compact && got.week > 0 && <span className="badges__week">+{got.week} this week</span>}
          </li>
        );
      })}
    </ul>
  );
}

/** Stars each week, with the total so far in the tooltip. */
export function WeeklyStars({ weeks: all }) {
  const weeks = all.slice(-WEEKS_SHOWN);
  if (weeks.length < 2) return null; // nothing to compare yet
  const top = Math.max(4, Math.ceil(Math.max(...weeks.map((w) => w.stars)) / 2) * 2);
  const day = (w) => formatDay(w.sunday, { month: "short", day: "numeric" });
  return (
    <div className="weekly-stars">
      <h3 className="report__heading">Stars each week</h3>
      <ColumnChart
        label="Stars each week"
        ticks={[0, top / 2, top]}
        formatTick={String}
        columns={weeks.map((w, i) => ({
          key: w.sunday,
          label: day(w),
          cap: i === weeks.length - 1 && w.stars > 0 ? String(w.stars) : null,
          parts: [{ size: w.stars, tone: "main" }],
          tip: [
            [w.stars, "this week"],
            [w.total, "this year so far"],
          ],
        }))}
      />
      <ChartNumbers head={["Week of", "Stars", "Year so far"]} rows={weeks.map((w) => [day(w), w.stars, w.total])} />
    </div>
  );
}
