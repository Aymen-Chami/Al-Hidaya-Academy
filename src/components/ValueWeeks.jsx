// The Principal's choice of each week's value. Without one, the six take turns.
import { useState } from "react";
import { weekApi } from "../api/endpoints";
import { formatDay } from "../lib/domain";
import { useAction, useResource } from "../lib/hooks";
import { VALUES, valueOfWeek } from "../lib/values";
import { ActionButton, Field } from "./ui";

export default function ValueWeeks({ notify }) {
  const weeks = useResource(weekApi.values, { interval: 0 });
  const [sunday, setSunday] = useState(null);
  if (!weeks.data) return null;
  const week = weeks.data.find((w) => w.sunday === sunday) ?? weeks.data[new Date().getDay() <= 1 ? 0 : 1]; // from Tuesday on, the next one
  return (
    <section className="panel section-gap" aria-labelledby="value-weeks-title">
      <h2 id="value-weeks-title" className="panel__title">
        Value of the week
      </h2>
      <p className="muted">Parents see it on their Home page from Tuesday, with a question for their child and something small to try. The six values take turns unless you choose one.</p>
      <div className="inline-form inline-form--fields section-gap--sm">
        <Field label="Sunday">
          <select className="input" value={week.sunday} onChange={(e) => setSunday(e.target.value)}>
            {weeks.data.map((w) => (
              <option key={w.sunday} value={w.sunday}>
                {formatDay(w.sunday, { month: "short", day: "numeric" })}: {valueOfWeek(w).label}
              </option>
            ))}
          </select>
        </Field>
        <ChooseValue key={`${week.sunday}-${week.value}-${week.chosen}-${week.note}`} week={week} notify={notify} reload={weeks.reload} />
      </div>
    </section>
  );
}

function ChooseValue({ week, notify, reload }) {
  const [value, setValue] = useState(week.chosen ? week.value : "");
  const [note, setNote] = useState(week.note ?? "");
  const { run, busy } = useAction(notify);
  const save = () => run("save", () => weekApi.setValue(week.sunday, { value: value || null, note: note.trim() || null }), { success: "Saved.", after: reload });
  return (
    <>
      <Field label="Value">
        <select className="input" value={value} onChange={(e) => setValue(e.target.value)}>
          <option value="">Take turns</option>
          {VALUES.map((v) => (
            <option key={v.value} value={v.value}>
              {v.label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="What to try at home" optional>
        <input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Leave empty for our own idea" />
      </Field>
      <ActionButton className="btn btn--primary" busy={busy === "save"} onClick={save}>
        Save
      </ActionButton>
    </>
  );
}
