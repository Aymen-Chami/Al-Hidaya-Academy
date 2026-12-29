// Emergency contacts, allergies and pickup. Parents fill it in per child; the teachers of that
// child's classes and staff see it from the attendance page.
import { useCallback, useState } from "react";
import { HeartPulse, Phone, TriangleAlert } from "lucide-react";
import { safetyApi } from "../api/endpoints";
import { useResource } from "../lib/hooks";
import { formatDate, fullName } from "../lib/domain";
import { ActionButton, ErrorState, Field, LoadingState, Pill } from "./ui";

const EMPTY = { allergies: "", contact1_name: "", contact1_phone: "", contact2_name: "", contact2_phone: "", pickup: "" };

export default function SafetyInfo({ student, run, busy }) {
  const fetcher = useCallback(() => safetyApi.student(student.id), [student.id]);
  const info = useResource(fetcher, { interval: 0 });
  const [editing, setEditing] = useState(false);
  if (info.loading || info.error) return null;
  const s = info.data;
  const key = `safety-${student.id}`;
  return (
    <section className="child-attendance" aria-label={`Safety information for ${student.first_name}`}>
      <header className="child-attendance__head">
        <h3 className="child-attendance__title">Safety information</h3>
        {!s && <Pill tone="warning">Missing</Pill>}
        {!editing && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setEditing(true)}>
            <HeartPulse size={15} aria-hidden="true" />
            {s ? "Edit" : "Add"}
          </button>
        )}
      </header>
      {editing ? (
        <SafetyForm
          value={s ?? EMPTY}
          busy={busy === key}
          onCancel={() => setEditing(false)}
          onSubmit={async (fields) => {
            const ok = await run(key, async () => (await safetyApi.save(student.id, fields), true), { success: "Safety information saved.", after: info.reload });
            if (ok) setEditing(false);
          }}
        />
      ) : s ? (
        <Details s={s} />
      ) : (
        <p className="muted">Please add an emergency contact and any allergies, so teachers know what to do.</p>
      )}
    </section>
  );
}

function SafetyForm({ value, busy, onSubmit, onCancel }) {
  const [f, setF] = useState(() => Object.fromEntries(Object.keys(EMPTY).map((k) => [k, value[k]])));
  const bind = (key) => ({ value: f[key], onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  return (
    <form className="stack section-gap--sm" onSubmit={(e) => (e.preventDefault(), onSubmit(f))}>
      <Field label="Allergies or medical needs" optional hint="Only your child's teachers and school staff see this.">
        <textarea className="input" rows={2} maxLength={1000} {...bind("allergies")} />
      </Field>
      <div className="form-row">
        <Field label="Emergency contact">
          <input className="input" required maxLength={120} placeholder="Name and relation" {...bind("contact1_name")} />
        </Field>
        <Field label="Their phone">
          <input className="input" type="tel" required minLength={5} maxLength={40} {...bind("contact1_phone")} />
        </Field>
      </div>
      <div className="form-row">
        <Field label="Second contact" optional>
          <input className="input" maxLength={120} {...bind("contact2_name")} />
        </Field>
        <Field label="Their phone" optional>
          <input className="input" type="tel" maxLength={40} {...bind("contact2_phone")} />
        </Field>
      </div>
      <Field label="Who may pick them up" optional>
        <textarea className="input" rows={2} maxLength={1000} {...bind("pickup")} />
      </Field>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy}>
          Save
        </ActionButton>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Details({ s }) {
  return (
    <dl className="safety">
      <div className={s.allergies ? "safety__alert" : undefined}>
        <dt>Allergies or medical needs</dt>
        <dd className="prewrap">{s.allergies || "None listed"}</dd>
      </div>
      <Contact label="Emergency contact" name={s.contact1_name} phone={s.contact1_phone} />
      {(s.contact2_name || s.contact2_phone) && <Contact label="Second contact" name={s.contact2_name} phone={s.contact2_phone} />}
      {s.pickup && (
        <div>
          <dt>May pick up</dt>
          <dd className="prewrap">{s.pickup}</dd>
        </div>
      )}
      <p className="muted">Updated {formatDate(s.updated_at)}</p>
    </dl>
  );
}

function Contact({ label, name, phone }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {name}{" "}
        {phone && (
          <a href={`tel:${phone}`}>
            <Phone size={13} aria-hidden="true" /> {phone}
          </a>
        )}
      </dd>
    </div>
  );
}

// The whole class, for teachers and staff.
export function ClassSafety({ classId }) {
  const fetcher = useCallback(() => safetyApi.classList(classId), [classId]);
  const list = useResource(fetcher, { interval: 0 });
  return (
    <section className="panel section-gap" aria-labelledby="class-safety">
      <h2 id="class-safety" className="panel__title">
        Safety information
      </h2>
      <p className="panel__subtitle">Filled in by parents. Please keep it private.</p>
      {list.loading ? (
        <LoadingState label="Loading…" />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : (
        <ul className="rows">
          {list.data.map((c) => (
            <li key={c.student_id} className="rows__item">
              <div className="rows__main">
                <p className="rows__title">
                  {fullName(c)}{" "}
                  {c.safety?.allergies && (
                    <Pill tone="danger">
                      <TriangleAlert size={12} aria-hidden="true" />
                      Medical note
                    </Pill>
                  )}
                </p>
                {c.parent && (
                  <p className="muted">
                    Parent: {c.parent.name} {c.parent.phone && <a href={`tel:${c.parent.phone}`}>{c.parent.phone}</a>}
                  </p>
                )}
                {c.safety ? <Details s={c.safety} /> : <p className="muted">Nothing added yet.</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
