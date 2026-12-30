// Children the school added (or imported) who have no parent account yet. Linking one gives the
// parent access to the child's records, so a person always confirms the match.
import { useState } from "react";
import { adminApi, childrenAdminApi } from "../api/endpoints";
import { useAction, useResource } from "../lib/hooks";
import { fullName, plural } from "../lib/domain";
import { ActionButton } from "./ui";

const fetchFamilies = () => adminApi.users({ role: undefined });

export default function UnlinkedChildren({ notify }) {
  const list = useResource(childrenAdminApi.unlinked, { interval: 0 });
  const [open, setOpen] = useState(false);
  const families = useResource(fetchFamilies, { interval: 0, enabled: open });
  if (!list.data?.length) return null;
  const matched = list.data.filter((c) => c.suggestions.length > 0).length;
  return (
    <section className="panel section-gap" aria-labelledby="unlinked-title">
      <div className="report__bar">
        <div className="rows__main">
          <h2 id="unlinked-title" className="panel__title">
            Children without a parent account
          </h2>
          <p className="panel__subtitle">
            {plural(list.data.length, "child", "ren")}
            {matched > 0 && `, ${matched} with a possible parent`}. Check it's the right family before linking: the parent will see the child's records.
          </p>
        </div>
        <button type="button" className="btn btn--ghost btn--sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? "Hide" : "Show"}
        </button>
      </div>
      {open && (
        <ul className="rows">
          {[...list.data]
            .sort((a, b) => b.suggestions.length - a.suggestions.length)
            .map((c) => (
              <Child key={c.student_id} child={c} families={families.data ?? []} notify={notify} reload={list.reload} />
            ))}
        </ul>
      )}
    </section>
  );
}

function Child({ child: c, families, notify, reload }) {
  const [family, setFamily] = useState(c.suggestions.length === 1 ? String(c.suggestions[0].id) : "");
  const { run, busy } = useAction(notify);
  return (
    <li className="rows__item rows__item--wrap">
      <div className="rows__main">
        <p className="rows__title">{fullName(c)}</p>
        <p className="muted">{c.classes || "No classes"}</p>
        {c.suggestions.map((s) => (
          <p key={s.id} className="muted">
            Possible match: {s.name} ({s.email}) added a child with this name.
          </p>
        ))}
      </div>
      <select className="input input--sm level-select" value={family} onChange={(e) => setFamily(e.target.value)} aria-label={`Parent of ${fullName(c)}`}>
        <option value="">Choose the parent…</option>
        {families
          .filter((u) => u.is_active)
          .map((u) => (
            <option key={u.id} value={u.id}>
              {fullName(u)} ({u.email})
            </option>
          ))}
      </select>
      <ActionButton
        className="btn btn--primary btn--sm"
        busy={busy === "link"}
        disabled={!family}
        onClick={() => run("link", () => childrenAdminApi.link(c.student_id, Number(family)), { success: `${c.first_name} was linked.`, after: reload })}
      >
        Link
      </ActionButton>
    </li>
  );
}
