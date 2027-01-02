// The attendance date: arrows step from one Sunday to the next, and the calendar is there for any other day.
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Field } from "./ui";
import { addDays, dayOfWeek, toDay } from "../lib/domain";

export default function SundayField({ day, setDay }) {
  const today = toDay(new Date());
  const before = addDays(day, -(dayOfWeek(day) || 7));
  const after = addDays(day, 7 - dayOfWeek(day));
  return (
    <div className="sunday-field">
      <button type="button" className="icon-btn sunday-field__step" aria-label="Previous Sunday" title="Previous Sunday" onClick={() => setDay(before)}>
        <ChevronLeft size={20} aria-hidden="true" />
      </button>
      <Field label="Date">
        <input className="input" type="date" value={day} max={today} onChange={(e) => e.target.value && setDay(e.target.value)} />
      </Field>
      <button type="button" className="icon-btn sunday-field__step" aria-label="Next Sunday" title="Next Sunday" disabled={after > today} onClick={() => setDay(after)}>
        <ChevronRight size={20} aria-hidden="true" />
      </button>
    </div>
  );
}
