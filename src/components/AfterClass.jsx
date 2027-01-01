// A teacher's checklist for the latest Sunday. What the app can see ticks itself; the teacher ticks the rest.
import { useState } from "react";
import { ChevronRight, Circle, CircleCheck, Plus, X } from "lucide-react";
import { checklistApi } from "../api/endpoints";
import { cx } from "../lib/cx";
import { formatDay, periodLabel } from "../lib/domain";
import { useAction, useResource } from "../lib/hooks";
import { ActionButton } from "./ui";

const PAGE = { attendance: (c) => `attendance?class=${c.id}`, stars: (c) => `progress?class=${c.id}`, progress: (c) => `progress?class=${c.id}`, newsletter: () => "newsletter" };

export default function AfterClass({ navigate, notify }) {
  const list = useResource(checklistApi.mine, { interval: 30000 });
  const [saving, setSaving] = useState({}); // ticks shown before the server has answered
  const { run } = useAction(notify);
  const d = list.data;
  if (!d || d.off || d.classes.length === 0) return null;
  const all = [...d.classes.flatMap((c) => c.items), ...d.general];
  const done = all.filter((i) => i.done).length;
  const tick = (item, on) =>
    run(`tick-${item.id}`, async () => {
      setSaving((s) => ({ ...s, [item.id]: on }));
      try {
        await checklistApi.tick(item.id, d.day, on);
      } finally {
        await list.reload();
        setSaving((s) => ({ ...s, [item.id]: undefined }));
      }
    });

  return (
    <section className="panel home-grid__wide" aria-labelledby="after-title">
      <div className="home-head">
        <h2 id="after-title" className="panel__title">
          After class checklist
        </h2>
        <span className="muted">
          {done} of {all.length} done
        </span>
      </div>
      <p className="muted">For Sunday, {formatDay(d.day, { month: "long", day: "numeric" })}. Tap a line to open its page. The newsletter is due by the end of Monday.</p>
      {done === all.length && (
        <p className="all-clear">
          <CircleCheck size={18} aria-hidden="true" />
          Everything is done. Thank you!
        </p>
      )}
      <div className="checklist">
        {d.classes.map((c) => (
          <div key={c.id}>
            <h3 className="rows__title">
              {c.name} <span className="muted">{periodLabel(c.period)}</span>
            </h3>
            {c.items.map((i) => (
              <Line key={i.key} item={i} onOpen={() => navigate(PAGE[i.key](c))} />
            ))}
          </div>
        ))}
        {d.general.length > 0 && (
          <div>
            <h3 className="rows__title">Before you finish</h3>
            {d.general.map((i) => {
              if (i.key === "hours") return <Line key="hours" item={i} onOpen={() => navigate("my-hours")} />;
              const on = saving[i.id] ?? i.done;
              return (
                <label key={i.id} className={cx("homework__item", on && "is-done")}>
                  <input type="checkbox" checked={on} onChange={(e) => tick(i, e.target.checked)} />
                  <span className="prewrap">{i.label}</span>
                </label>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}

function Line({ item, onOpen }) {
  const Icon = item.done ? CircleCheck : Circle;
  return (
    <button type="button" className={cx("checklist__line", item.done && "is-done")} onClick={onOpen}>
      <Icon size={22} aria-hidden="true" />
      <span>{item.label}</span>
      <span className="sr-only">{item.done ? "done" : "not done yet"}</span>
      <ChevronRight size={16} aria-hidden="true" />
    </button>
  );
}

/** The Principal's own lines on every teacher's checklist. */
export function ChecklistItems({ notify }) {
  const items = useResource(checklistApi.items, { interval: 0 });
  const [name, setName] = useState("");
  const { run, busy } = useAction(notify);
  if (!items.data) return null;
  return (
    <section className="panel" aria-labelledby="checklist-title">
      <h2 id="checklist-title" className="panel__title">
        Teachers' checklist after class
      </h2>
      <p className="muted">It already has attendance, stars for our values, a level or comment, the newsletter and hours, and these tick themselves. Add anything else teachers should remember, and they tick it on their Home page.</p>
      <ul className="chip-list section-gap--sm">
        {items.data.map((i) => (
          <li key={i.id} className="chip chip--static">
            {i.name}
            <button type="button" className="chip__remove" disabled={busy === `remove-${i.id}`} onClick={() => run(`remove-${i.id}`, () => checklistApi.removeItem(i.id), { success: "Removed from the checklist.", after: items.reload })} aria-label={`Remove ${i.name}`}>
              <X size={13} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      <form
        className="inline-form"
        onSubmit={async (e) => {
          e.preventDefault();
          if (await run("add", () => checklistApi.addItem(name.trim()), { success: "Added. Teachers see it from the next Sunday on.", after: items.reload })) setName("");
        }}
      >
        <input className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} aria-label="New checklist item" placeholder="For example: Clean up the classroom" />
        <ActionButton type="submit" className="btn btn--ghost" busy={busy === "add"} disabled={!name.trim()}>
          <Plus size={16} aria-hidden="true" />
          Add
        </ActionButton>
      </form>
    </section>
  );
}
