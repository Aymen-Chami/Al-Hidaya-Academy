// Students whose name matches what was typed, each with a button per class to open them there, and one for
// their whole report card where `onReport` is given.
import { UserRound } from "lucide-react";
import { fullName, periodLabel } from "../lib/domain";

const MOST = 12;

export default function StudentMatches({ found, classes, onOpen, onReport }) {
  if (found.length === 0) return null;
  return (
    <section className="attendance-group" aria-label="Students found">
      <h2 className="attendance-group__title">Students</h2>
      <ul className="student-matches">
        {found.slice(0, MOST).map((s) => (
          <li key={s.student_id} className="student-match">
            <span className="student-match__name">
              <UserRound size={18} aria-hidden="true" />
              {fullName(s)}
            </span>
            <span className="student-match__classes">
              {onReport && (
                <button type="button" className="btn btn--primary btn--sm" aria-label={`Report card for ${fullName(s)}`} onClick={() => onReport(s)}>
                  Report card
                </button>
              )}
              {onReport && <span className="muted">Add progress in:</span>}
              {s.class_ids
                .map((id) => classes.find((c) => c.id === id))
                .filter(Boolean)
                .map((c) => (
                  <button key={c.id} type="button" className="btn btn--ghost btn--sm" aria-label={`${fullName(s)} in ${c.name}`} onClick={() => onOpen(c, s)}>
                    {c.name}
                    <span className="muted">{periodLabel(c.period)}</span>
                  </button>
                ))}
            </span>
          </li>
        ))}
      </ul>
      {found.length > MOST && <p className="muted">{found.length - MOST} more. Type more of the name.</p>}
    </section>
  );
}
