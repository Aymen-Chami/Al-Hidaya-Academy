// The top of a parent's Home: what's new about each child since Tuesday, the value of the week to talk about,
// home stars, and the family's streak. It changes each week, so there's a reason to come back.
import { useState } from "react";
import { Flame, Heart, House, Star } from "lucide-react";
import { weekApi } from "../api/endpoints";
import { cx } from "../lib/cx";
import { formatDay, plural } from "../lib/domain";
import { useAction, useResource } from "../lib/hooks";
import { VALUES, valueOfWeek } from "../lib/values";

// `children` is the to-do list: it stays near the top, right under the value.
export default function WeekAtHome({ homework, notify, onStar, children }) {
  const res = useResource(weekApi.mine, { interval: 60000 });
  const d = res.data;
  if (!d || d.children.length === 0) return children;
  const value = valueOfWeek(d.value);
  const left = (id) => homework?.filter((h) => h.student_id === id && !h.done).length ?? 0;
  return (
    <>
      <section className="panel week-value home-grid__wide" aria-labelledby="week-title">
        <img src={value.image} alt="" />
        <div className="week-value__text">
          <p className="week-value__eyebrow">Value of the week</p>
          <h2 id="week-title" className="panel__title">
            {value.label}
          </h2>
          <p>{value.about}</p>
          <p>
            <strong>Try at home:</strong> {value.idea}
          </p>
        </div>
        <Streak streak={d.streak} />
      </section>
      {children}
      {d.children.map((c) => (
        <ChildWeek key={c.student_id} child={c} value={value} week={d} homework={left(c.student_id)} notify={notify} reload={() => (res.reload(), onStar())} />
      ))}
      <Thanks teachers={d.teachers} notify={notify} reload={res.reload} />
    </>
  );
}

function Streak({ streak: { weeks, this_week: done } }) {
  return (
    <div className={cx("streak", done && "is-on")}>
      <Flame size={26} aria-hidden="true" />
      <strong>{weeks === 0 ? "Start a streak" : weeks === 1 ? "1 week" : `${weeks} weeks in a row`}</strong>
      <span>{done ? "This week is done" : "Tick homework or give a home star"}</span>
    </div>
  );
}

function ChildWeek({ child: c, value, week, homework, notify, reload }) {
  const [more, setMore] = useState(false);
  const { run, busy } = useAction(notify);
  const today = (v) => c.home.some((h) => h.value === v && h.day === week.today);
  const toggle = (v) => {
    const on = !today(v);
    run(`home-${v}`, () => weekApi.homeStar(c.student_id, v, on), { success: on ? `A home star for ${c.first_name}!` : "Taken back.", after: reload });
  };
  const stars = c.stars.reduce((n, s) => n + s.stars, 0);
  const covered = c.classes.filter((x) => x.covered);
  return (
    <section className="panel child-week" aria-labelledby={`week-${c.student_id}`}>
      <div>
        <h2 id={`week-${c.student_id}`} className="panel__title">
          This week with {c.first_name}
        </h2>
        <p className="muted">Since Sunday, {formatDay(week.sunday, { month: "long", day: "numeric" })}</p>
      </div>
      {covered.map((x) => (
        <div key={x.id}>
          <h3 className="rows__title">{x.name}</h3>
          <p className="prewrap clamp">{x.covered}</p>
        </div>
      ))}
      {covered.length === 0 && <p className="muted">No newsletter for this Sunday.</p>}
      <p className="child-week__stars">
        <Star size={18} aria-hidden="true" />
        {stars === 0 ? (
          <span>No new stars in class yet.</span>
        ) : (
          <span>
            <strong>{plural(stars, "star")}</strong> in class: {c.stars.map((s) => `${VALUES.find((v) => v.value === s.value).label}${s.stars > 1 ? ` (${s.stars})` : ""}`).join(", ")}
          </span>
        )}
      </p>
      {homework > 0 && (
        <button type="button" className="btn btn--link" onClick={() => document.getElementById("homework-title")?.scrollIntoView({ behavior: "smooth", block: "center" })}>
          {homework} homework to do
        </button>
      )}
      <p className="child-week__ask">
        Ask {c.first_name}: <strong>{value.ask}</strong>
      </p>
      <div className="child-week__home">
        <button type="button" className={cx("btn", today(value.value) ? "btn--ghost" : "btn--primary")} aria-pressed={today(value.value)} disabled={busy === `home-${value.value}`} onClick={() => toggle(value.value)}>
          <House size={16} aria-hidden="true" />
          {today(value.value) ? "Home star given today" : "I saw it at home: give a star"}
        </button>
        <button type="button" className="btn btn--link" aria-expanded={more} onClick={() => setMore(!more)}>
          Another value
        </button>
      </div>
      {more && (
        <div className="home-values">
          {VALUES.filter((v) => v.value !== value.value).map((v) => (
            <button key={v.value} type="button" className={cx("value-picker__item", today(v.value) && "is-on")} aria-pressed={today(v.value)} disabled={busy === `home-${v.value}`} onClick={() => toggle(v.value)}>
              <img src={v.image} alt="" />
              <span>{v.label}</span>
            </button>
          ))}
        </div>
      )}
      <p className="muted">{c.home.length > 0 && `${plural(c.home.length, "home star")} this week. `}Home stars are for encouragement and don't make points.</p>
    </section>
  );
}

function Thanks({ teachers, notify, reload }) {
  const { run, busy } = useAction(notify);
  if (teachers.length === 0) return null;
  return (
    <section className="panel" aria-labelledby="thanks-title">
      <h2 id="thanks-title" className="panel__title">
        Thank a teacher
      </h2>
      <p className="muted">One tap sends “JazakumAllahu khairan” from you, once a week.</p>
      <ul className="rows">
        {teachers.map((t) => (
          <li key={t.id} className="rows__item">
            <span className="rows__main rows__title">{t.name}</span>
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              disabled={t.thanked || busy === `thank-${t.id}`}
              aria-label={t.thanked ? `${t.name} was thanked this week` : `Thank ${t.name}`}
              onClick={() => run(`thank-${t.id}`, () => weekApi.thank(t.id), { success: `${t.name} will see your thanks.`, after: reload })}
            >
              <Heart size={15} fill={t.thanked ? "currentColor" : "none"} aria-hidden="true" />
              {t.thanked ? "Thanked" : "Thank"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** For teachers: the value to use this Sunday, and the thanks families sent in the last 30 days. */
export function TeacherValue() {
  const weeks = useResource(weekApi.values, { interval: 0 });
  const thanks = useResource(weekApi.thanks, { interval: 300000 });
  if (!weeks.data) return null;
  const week = weeks.data[new Date().getDay() === 0 ? 0 : 1]; // on other days, teachers prepare the next one
  const value = valueOfWeek(week);
  const names = [...new Set((thanks.data ?? []).map((t) => t.name))];
  return (
    <section className="panel week-value home-grid__wide" aria-labelledby="teach-value-title">
      <img src={value.image} alt="" />
      <div className="week-value__text">
        <p className="week-value__eyebrow">Value for Sunday, {formatDay(week.sunday, { month: "long", day: "numeric" })}</p>
        <h2 id="teach-value-title" className="panel__title">
          {value.label}
        </h2>
        <p>{value.about} Families hear about it on Tuesday.</p>
        {names.length > 0 && (
          <p className="week-value__thanks">
            <Heart size={16} fill="currentColor" aria-hidden="true" />
            <span>
              <strong>JazakumAllahu khairan</strong> from {names.join(", ")}
            </span>
          </p>
        )}
      </div>
    </section>
  );
}
