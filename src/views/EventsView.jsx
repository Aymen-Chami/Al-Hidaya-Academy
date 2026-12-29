// Event sign-up sheets. Staff list what an event needs; everyone fills it in, live: the page
// refreshes every few seconds, so parents see what others are bringing.
import { useState } from "react";
import { ArrowDown, ArrowUp, HandHeart, Pencil, Plus, Trash2, X } from "lucide-react";
import { eventsApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction, useResource } from "../lib/hooks";
import { formatDay, plural, toDay } from "../lib/domain";

const LIVE_MS = 5000;

export default function EventsView({ notify }) {
  const { user } = useAuth();
  const admin = isAdmin(user);
  const sheets = useResource(eventsApi.list, { interval: LIVE_MS });
  const [adding, setAdding] = useState(false);
  const { run, busy } = useAction(notify);
  return (
    <div className="page">
      <PageHeader
        eyebrow="School"
        icon={HandHeart}
        title="Event sign-up"
        description={admin ? "Parents see first names, last initials and what each person brings. Only staff see full names." : "Help out, or bring something. Other parents see your first name, last initial and what you bring."}
        actions={
          admin && (
            <button type="button" className={cx("btn", adding ? "btn--ghost" : "btn--primary")} aria-expanded={adding} onClick={() => setAdding((a) => !a)}>
              {!adding && <Plus size={16} aria-hidden="true" />}
              {adding ? "Close" : "New sign-up sheet"}
            </button>
          )
        }
      />
      {admin && adding && (
        <SheetForm
          busy={busy === "add"}
          onSubmit={async (fields) => {
            const success = fields.announce ? "The sheet is open, and families were emailed." : "The sheet is open.";
            if (await run("add", () => eventsApi.add(fields), { success, after: sheets.reload })) setAdding(false);
          }}
        />
      )}
      {sheets.loading ? (
        <LoadingState label="Loading…" />
      ) : !sheets.data ? (
        <ErrorState error={sheets.error} onRetry={sheets.reload} />
      ) : sheets.data.length === 0 ? (
        <EmptyState icon={HandHeart} title="Nothing to sign up for right now">
          {admin ? "Open a sheet for your next event." : "The school will email you when there's an event."}
        </EmptyState>
      ) : (
        <div className="stack">
          {sheets.data.map((s) => (
            <Sheet key={s.id} sheet={s} admin={admin} run={run} busy={busy} reload={sheets.reload} />
          ))}
        </div>
      )}
    </div>
  );
}

function Sheet({ sheet: s, admin, run, busy, reload }) {
  const [mode, setMode] = useState(null); // "edit" | "remove"
  const key = `sheet-${s.id}`;
  const taken = s.items.reduce((n, i) => n + i.people.length, 0);
  const helpers = new Set(s.items.flatMap((i) => i.people.map((p) => p.email))).size;
  if (mode === "edit") {
    return (
      <SheetForm
        saved={s}
        busy={busy === key}
        onCancel={() => setMode(null)}
        onSubmit={async (fields) => {
          if (await run(key, async () => (await eventsApi.edit(s.id, fields), true), { success: "Saved.", after: reload })) setMode(null);
        }}
      />
    );
  }
  return (
    <article className="panel">
      <div className="report__bar">
        <div className="rows__main">
          <h2 className="panel__title">{s.title}</h2>
          <p className="muted">{formatDay(s.day, { weekday: "long", month: "long", day: "numeric" })}</p>
        </div>
        {admin && (
          <span className="announcement__tools">
            <button type="button" className="icon-btn" aria-label={`Edit ${s.title}`} onClick={() => setMode("edit")}>
              <Pencil size={16} aria-hidden="true" />
            </button>
            <button type="button" className="icon-btn icon-btn--danger" aria-label={`Remove ${s.title}`} onClick={() => setMode("remove")}>
              <Trash2 size={16} aria-hidden="true" />
            </button>
          </span>
        )}
      </div>
      {s.details && <p className="prewrap section-gap--sm">{s.details}</p>}
      {mode === "remove" && (
        <ConfirmStrip
          title={`Remove “${s.title}”?`}
          body={taken > 0 ? `Everyone who signed up (${helpers}) gets an email that it's cancelled.` : "No one has signed up yet."}
          confirmLabel="Remove"
          busy={busy === key}
          onCancel={() => setMode(null)}
          onConfirm={() => run(key, () => eventsApi.remove(s.id), { success: "Removed.", after: reload })}
        />
      )}
      <ul className="rows">
        {s.items.map((i) => (
          <Item key={i.id} item={i} run={run} busy={busy} reload={reload} />
        ))}
      </ul>
    </article>
  );
}

function Item({ item: i, run, busy, reload }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const mine = i.people.find((p) => p.mine);
  const left = i.spots - i.people.length;
  const bring = i.kind === "bring";
  const key = `item-${i.id}`;
  const signUp = async () => {
    const ok = await run(key, async () => (await eventsApi.signUp(i.id, note.trim()), true), { success: "Thank you! You're on the list.", after: reload });
    if (ok) setOpen(false);
  };
  return (
    <li className="rows__item rows__item--wrap">
      <div className="rows__main">
        <p className="rows__title">{i.name}</p>
        <p className="muted">{bring ? "Bring" : "Help"}</p>
        {i.people.length > 0 && (
          <ul className="takers" aria-label={`Signed up for ${i.name}`}>
            {i.people.map((p, n) => (
              <li key={`${p.name}-${n}`} className={cx(p.mine && "is-mine")}>
                {p.mine ? "You" : p.email ? <a href={`mailto:${p.email}`}>{p.name}</a> : p.name}
                {p.note && `: ${p.note}`}
              </li>
            ))}
          </ul>
        )}
      </div>
      <Pill tone={left === 0 ? "success" : "info"}>{left === 0 ? "Full" : `${left} of ${plural(i.spots, "spot")} left`}</Pill>
      <div className="rows__tools">
        {mine ? (
          <>
            <button type="button" className="btn btn--ghost btn--sm" aria-expanded={open} onClick={() => (setNote(mine.note), setOpen((o) => !o))}>
              {mine.note || !bring ? "Change note" : "Say what you'll bring"}
            </button>
            <ActionButton className="btn btn--ghost btn--sm" busy={busy === key} aria-label={`Take my name off ${i.name}`} onClick={() => run(key, () => eventsApi.stepBack(i.id), { success: "You're off the list.", after: reload })}>
              Take my name off
            </ActionButton>
          </>
        ) : (
          left > 0 && (
            <button type="button" className="btn btn--primary btn--sm" aria-expanded={open} aria-label={`Sign up for ${i.name}`} onClick={() => (setNote(""), setOpen((o) => !o))}>
              Sign up
            </button>
          )
        )}
      </div>
      {open && (mine || left > 0) && (
        <form className="rows__form inline-form inline-form--fields" onSubmit={(e) => (e.preventDefault(), signUp())}>
          <Field label={bring ? "What will you bring?" : "Note"} optional>
            <input className="input" value={note} maxLength={100} autoFocus placeholder={bring ? "Fruit salad" : "I can come at 9:30"} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <ActionButton type="submit" className="btn btn--primary" busy={busy === key}>
            {mine ? "Save" : "Put me down"}
          </ActionButton>
        </form>
      )}
    </li>
  );
}

let nextKey = 0;
const blankLine = (kind = "bring") => ({ key: `new-${nextKey++}`, id: null, kind, name: "", spots: "1", taken: 0 });

function SheetForm({ saved, busy, onSubmit, onCancel }) {
  const [f, setF] = useState({ title: saved?.title ?? "", day: saved?.day ?? "", details: saved?.details ?? "" });
  const [lines, setLines] = useState(() => saved?.items.map((i) => ({ key: `id-${i.id}`, id: i.id, kind: i.kind, name: i.name, spots: String(i.spots), taken: i.people.length })) ?? [blankLine("bring"), blankLine("help")]);
  const [announce, setAnnounce] = useState(true);
  const bind = (key) => ({ value: f[key], onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  const change = (key, fields) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...fields } : l)));
  const move = (n, by) =>
    setLines((ls) => {
      const next = [...ls];
      [next[n], next[n + by]] = [next[n + by], next[n]];
      return next;
    });
  const filled = lines.filter((l) => l.name.trim());

  const submit = (e) => {
    e.preventDefault();
    const items = filled.map((l) => ({ id: l.id, kind: l.kind, name: l.name.trim(), spots: Number(l.spots) }));
    onSubmit({ ...f, title: f.title.trim(), items, ...(!saved && { announce }) });
  };
  return (
    <form className="panel stack section-gap" onSubmit={submit}>
      <div className="form-grid form-grid--even">
        <Field label="Event">
          <input className="input" required maxLength={saved ? 120 : 110} placeholder="Family potluck" {...bind("title")} />
        </Field>
        <Field label="Day">
          <input className="input" type="date" required min={saved ? undefined : toDay(new Date())} {...bind("day")} />
        </Field>
      </div>
      <Field label="Details" optional>
        <textarea className="input" rows={2} maxLength={1000} placeholder="Time, place, no nuts…" {...bind("details")} />
      </Field>
      <fieldset className="lines">
        <legend className="field__label">What do you need?</legend>
        {lines.map((l, n) => (
          <div key={l.key} className="lines__row">
            <select className="input" aria-label={`Line ${n + 1}: type`} value={l.kind} onChange={(e) => change(l.key, { kind: e.target.value })}>
              <option value="bring">Bring</option>
              <option value="help">Help</option>
            </select>
            <input className="input lines__name" aria-label={`Line ${n + 1}: what`} maxLength={120} placeholder={l.kind === "bring" ? "Snacks" : "Set up tables"} value={l.name} onChange={(e) => change(l.key, { name: e.target.value })} />
            <label className="lines__spots">
              <input className="input" type="number" aria-label={`Line ${n + 1}: how many people`} required min={Math.max(1, l.taken)} max="100" value={l.spots} onChange={(e) => change(l.key, { spots: e.target.value })} />
              people
            </label>
            <span className="lines__tools">
              <button type="button" className="icon-btn" disabled={n === 0} aria-label={`Move line ${n + 1} up`} onClick={() => move(n, -1)}>
                <ArrowUp size={16} aria-hidden="true" />
              </button>
              <button type="button" className="icon-btn" disabled={n === lines.length - 1} aria-label={`Move line ${n + 1} down`} onClick={() => move(n, 1)}>
                <ArrowDown size={16} aria-hidden="true" />
              </button>
              <button type="button" className="icon-btn icon-btn--danger" disabled={lines.length === 1 || l.taken > 0} title={l.taken > 0 ? "People have signed up for this" : undefined} aria-label={`Remove line ${n + 1}`} onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>
                <X size={16} aria-hidden="true" />
              </button>
            </span>
          </div>
        ))}
        <button type="button" className="btn btn--ghost btn--sm" disabled={lines.length >= 30} onClick={() => setLines((ls) => [...ls, blankLine()])}>
          <Plus size={15} aria-hidden="true" />
          Add a line
        </button>
      </fieldset>
      {!saved && (
        <label className="check">
          <input type="checkbox" checked={announce} onChange={(e) => setAnnounce(e.target.checked)} />
          Announce it now and email every family
        </label>
      )}
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!f.title.trim() || !f.day || filled.length === 0}>
          {saved ? "Save" : "Open the sheet"}
        </ActionButton>
        {onCancel && (
          <button type="button" className="btn btn--ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
