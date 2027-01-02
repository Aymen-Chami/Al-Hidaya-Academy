// What makes up a teacher's rating. The Principal sees everyone's in Reports, a teacher only their own on Home.
import { useState } from "react";
import { ChevronDown, Star } from "lucide-react";
import { checklistApi } from "../api/endpoints";
import { useResource } from "../lib/hooks";
import { RATING_PARTS } from "../lib/rating";

export const Rating = ({ score }) => (
  <span className="rating">
    <Star size={16} aria-hidden="true" />
    <strong>{(score / 20).toFixed(1)}</strong> of 5
  </span>
);

export function MyRating() {
  const res = useResource(checklistApi.rating, { interval: 120000 });
  const [open, setOpen] = useState(false);
  const t = res.data;
  if (!t || t.score == null) return null;
  return (
    <section className="panel home-grid__wide" aria-labelledby="rating-title">
      <div className="home-head">
        <h2 id="rating-title" className="panel__title">
          My rating
        </h2>
        <Rating score={t.score} />
      </div>
      <p className="muted">The last 4 school days. Only you and the Principal see it.</p>
      <ul className="my-rating">
        {RATING_PARTS.map(({ key, label, of }) => {
          const [done, due] = of(t);
          return (
            <li key={key}>
              <span>{label}</span>
              <strong>{due > 0 ? `${Math.round((100 * done) / due)}%` : "–"}</strong>
              <span className="bar" aria-hidden="true">
                <i style={{ width: due > 0 ? `${(100 * done) / due}%` : 0 }} />
              </span>
              <span className="table__sub">{due > 0 ? `${done} of ${due}` : "nothing due yet"}</span>
            </li>
          );
        })}
      </ul>
      <button type="button" className="btn btn--link my-rating__more" aria-expanded={open} onClick={() => setOpen(!open)}>
        How it's counted
        <ChevronDown size={16} aria-hidden="true" />
      </button>
      {open && <RatingHelp />}
    </section>
  );
}

export function RatingHelp() {
  return (
    <ul className="rating-parts">
      {RATING_PARTS.map((p) => (
        <li key={p.key}>
          {p.label}: {p.means}.
        </li>
      ))}
      <li>Each part counts the same. One with nothing due yet is left out.</li>
    </ul>
  );
}
