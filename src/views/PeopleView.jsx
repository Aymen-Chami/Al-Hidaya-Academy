// Accounts. Management can look; only the Principal creates staff accounts, changes roles
// or deactivates people (the server enforces this). A prepared account is activated when the
// person signs up with that email — they keep the role set here.
import { useCallback, useId, useState } from "react";
import { FileUp, MailPlus, Pencil, ShieldAlert, UserPlus, Users } from "lucide-react";
import { adminApi } from "../api/endpoints";
import { ROLE_LABELS, isPrincipal, useAuth } from "../auth/context";
import DataTable from "../components/DataTable";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill, SearchField, Segmented } from "../components/ui";
import { useAction, useDebounced, useResource } from "../lib/hooks";
import { formatDate, fullName, periodLabel } from "../lib/domain";
import UnlinkedChildren from "../components/UnlinkedChildren";

const ROLES = ["family", "teacher", "management", "principal"];

export default function PeopleView({ notify, navigate, params }) {
  const { user } = useAuth();
  const principal = isPrincipal(user);
  const [role, setRole] = useState("all");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState(null);
  const [adding, setAdding] = useState(params.has("add"));
  const q = useDebounced(query.trim(), 250);
  const fetcher = useCallback(() => adminApi.users({ role: role === "all" ? undefined : role, q: q || undefined }), [role, q]);
  const res = useResource(fetcher, { interval: 0 });
  const { run, busy } = useAction(notify);
  const searchId = useId();

  const columns = [
    {
      key: "name",
      label: "Name",
      brief: true,
      value: fullName,
      render: (u) => (
        <>
          <strong>
            {fullName(u)}
            {u.id === user.id && <span className="person__you">You</span>}
          </strong>
          <span className="table__sub">
            <a href={`mailto:${u.email}`}>{u.email}</a>
          </span>
          {u.phone && (
            <span className="table__sub">
              <a href={`tel:${u.phone}`}>{u.phone}</a>
            </span>
          )}
          {u.pending_email && <span className="table__sub">Waiting for {u.pending_email} to be confirmed</span>}
        </>
      ),
    },
    {
      key: "children",
      label: "Children and classes",
      render: (u) =>
        (u.children.length > 0 || u.teaches.length > 0) && (
          <ul className="person-children">
            {u.children.map((k) => (
              <li key={k.id}>
                {fullName(k)}
                {k.classes.map((c) => (
                  <span key={c.name + c.period} className="table__sub">
                    {periodLabel(c.period)}: {c.name}, {c.teacher ?? "no teacher"}
                  </span>
                ))}
                {k.classes.length === 0 && <span className="table__sub">No classes yet</span>}
              </li>
            ))}
            {u.teaches.map((c) => (
              <li key={c.name + c.period}>
                Teaches {c.name}
                <span className="table__sub">{periodLabel(c.period)}</span>
              </li>
            ))}
          </ul>
        ),
    },
    {
      key: "role",
      label: "Role",
      value: (u) => ROLES.indexOf(u.role),
      render: (u) =>
        principal && u.id !== user.id ? (
          <select
            className="input input--sm"
            aria-label={`Role for ${fullName(u)}`}
            value={u.role}
            disabled={busy === `role-${u.id}`}
            onChange={(e) =>
              run(`role-${u.id}`, () => adminApi.updateUser(u.id, { role: e.target.value }), {
                success: `${u.first_name} is now ${ROLE_LABELS[e.target.value].toLowerCase()}.`,
                after: res.reload,
              })
            }
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </select>
        ) : (
          ROLE_LABELS[u.role]
        ),
    },
    {
      key: "status",
      label: "Status",
      brief: true,
      value: (u) => (!u.is_active ? 2 : u.activated ? 0 : 1),
      render: (u) =>
        !u.is_active ? (
          <Pill>Deactivated</Pill>
        ) : u.activated ? (
          <Pill tone="success">Active</Pill>
        ) : (
          <span title="They haven't signed up with this email yet">
            <Pill tone="warning">
              <MailPlus size={12} aria-hidden="true" />
              Invited
            </Pill>
          </span>
        ),
    },
    principal && {
      key: "actions",
      label: "",
      end: true,
      render: (u) => (
        <span className="table__actions">
          <button type="button" className="btn btn--ghost btn--sm" aria-expanded={editing === u.id} aria-label={`Edit ${fullName(u)}`} onClick={() => setEditing(editing === u.id ? null : u.id)}>
            <Pencil size={15} aria-hidden="true" />
            Edit
          </button>
          {u.id !== user.id && (
            <ActionButton
              className={u.is_active ? "btn btn--danger-ghost btn--sm" : "btn btn--ghost btn--sm"}
              busy={busy === `active-${u.id}`}
              onClick={() =>
                run(`active-${u.id}`, () => adminApi.updateUser(u.id, { is_active: !u.is_active }), {
                  success: u.is_active ? `${u.first_name} was deactivated and signed out.` : `${u.first_name} was reactivated.`,
                  after: res.reload,
                })
              }
            >
              {u.is_active ? "Deactivate" : "Reactivate"}
            </ActionButton>
          )}
        </span>
      ),
    },
  ].filter(Boolean);

  return (
    <div className="page">
      <PageHeader
        eyebrow="People"
        icon={Users}
        title="Accounts"
        description="Families, teachers and staff. Add a teacher here, then they sign up with the same email to set a password."
        actions={
          principal && (
            <>
              <button type="button" className="btn btn--ghost" onClick={() => navigate("import")}>
                <FileUp size={16} aria-hidden="true" />
                Import from Excel
              </button>
              <button type="button" className="btn btn--primary" aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
                <UserPlus size={16} aria-hidden="true" />
                Add account
              </button>
            </>
          )
        }
      />

      {adding && (
        <section className="panel section-gap" aria-labelledby="new-account-title">
          <h2 id="new-account-title" className="panel__title">
            Add an account
          </h2>
          <p className="panel__subtitle section-gap--sm">We'll email them an invitation to finish signing up.</p>
          <NewAccountForm
            busy={busy === "create"}
            onSubmit={(values) =>
              run("create", () => adminApi.createUser(values), {
                success: (u) => `${fullName(u)} was added as ${ROLE_LABELS[u.role].toLowerCase()}.`,
                after: res.reload,
              })
            }
          />
        </section>
      )}
      {!principal && (
        <p className="notice">
          <ShieldAlert size={18} aria-hidden="true" /> Only the Principal can add accounts or change roles.
        </p>
      )}

      <UnlinkedChildren notify={notify} />

      <div className="queue-toolbar">
        <Segmented
          label="Filter by role"
          options={[{ value: "all", label: "Everyone" }, ...ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))]}
          value={role}
          onChange={setRole}
        />
        <SearchField id={searchId} query={query} setQuery={setQuery} compact label="Search people" placeholder="Parent, child, teacher or email" />
      </div>

      {res.loading ? (
        <LoadingState label="Loading accounts…" />
      ) : !res.data ? (
        <ErrorState error={res.error} onRetry={res.reload} />
      ) : res.data.length === 0 ? (
        <EmptyState icon={Users} title="No accounts match">
          Try another name, email, child or role.
        </EmptyState>
      ) : (
        <DataTable label="Accounts" columns={columns} rows={res.data} initialSort="name" rowLabel={fullName} rowClass={(u) => !u.is_active && "is-inactive"} renderDetail={(u) => editing === u.id && <EditPerson person={u} notify={notify} reload={res.reload} onDone={() => setEditing(null)} />} />
      )}
    </div>
  );
}

// Names and phone change at once. A new email has to be confirmed by whoever reads it first.
function EditPerson({ person: u, notify, reload, onDone }) {
  const [form, setForm] = useState({ first_name: u.first_name, last_name: u.last_name, display_name: u.display_name ?? "", phone: u.phone ?? "", email: u.pending_email ?? u.email });
  const { run, busy } = useAction(notify);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const email = form.email.trim().toLowerCase();
  const newEmail = email !== (u.pending_email ?? u.email);
  const submit = async (e) => {
    e.preventDefault();
    const names = { first_name: form.first_name.trim(), last_name: form.last_name.trim(), phone: form.phone.trim() || null };
    if (u.role !== "family") names.display_name = form.display_name.trim() || null;
    const saved = await run("save", async () => {
      await adminApi.updateUser(u.id, names);
      return newEmail ? adminApi.changeEmail(u.id, email) : u;
    }, { success: (r) => (newEmail && r.pending_email ? `Saved. We sent a link to ${r.pending_email} to confirm.` : "Saved."), after: reload });
    if (saved) onDone();
  };
  const cancelChange = () => run("cancel", () => adminApi.changeEmail(u.id, u.email), { success: "The email stays as it was.", after: () => (reload(), onDone()) });
  return (
    <form className="rows__form stack" onSubmit={submit} aria-label={`Edit ${fullName(u)}`}>
      <div className="form-row">
        <Field label="First name">
          <input className="input" required maxLength={80} value={form.first_name} onChange={set("first_name")} autoComplete="off" />
        </Field>
        <Field label="Last name">
          <input className="input" required maxLength={80} value={form.last_name} onChange={set("last_name")} autoComplete="off" />
        </Field>
        {u.role !== "family" && (
          <Field label="Name parents see" optional hint="Such as Sr. Aisha.">
            <input className="input" maxLength={80} value={form.display_name} onChange={set("display_name")} autoComplete="off" />
          </Field>
        )}
        <Field label="Phone" optional>
          <input className="input" type="tel" maxLength={30} value={form.phone} onChange={set("phone")} autoComplete="off" />
        </Field>
        <Field label="Email" hint={u.activated ? "They log in with it, so a new one starts working once they press the link we send to it." : "They haven't signed up yet, so they get a new invitation."}>
          <input className="input" type="email" required value={form.email} onChange={set("email")} autoComplete="off" />
        </Field>
      </div>
      <p className="muted">Joined {formatDate(u.created_at)}</p>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy === "save"} disabled={!form.first_name.trim() || !form.last_name.trim() || !email.includes("@")}>
          Save
        </ActionButton>
        <button type="button" className="btn btn--ghost" onClick={onDone}>
          Cancel
        </button>
        {u.pending_email && (
          <ActionButton className="btn btn--link" busy={busy === "cancel"} onClick={cancelChange}>
            Keep {u.email} instead
          </ActionButton>
        )}
      </div>
    </form>
  );
}

function NewAccountForm({ onSubmit, busy }) {
  const empty = { email: "", first_name: "", last_name: "", role: "teacher", send_invite: true };
  const [form, setForm] = useState(empty);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const valid = form.email.includes("@") && form.first_name.trim() && form.last_name.trim();

  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        if (!valid) return;
        const created = await onSubmit({ ...form, email: form.email.trim(), first_name: form.first_name.trim(), last_name: form.last_name.trim() });
        if (created) setForm(empty);
      }}
    >
      <div className="form-grid form-grid--people">
        <Field label="Email" className="form-grid__name">
          <input className="input" type="email" value={form.email} onChange={set("email")} autoComplete="off" />
        </Field>
        <Field label="First name">
          <input className="input" value={form.first_name} onChange={set("first_name")} autoComplete="off" />
        </Field>
        <Field label="Last name">
          <input className="input" value={form.last_name} onChange={set("last_name")} autoComplete="off" />
        </Field>
        <Field label="Role">
          <select className="input" value={form.role} onChange={set("role")}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div className="panel__footer">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!valid}>
          <UserPlus size={16} aria-hidden="true" />
          Add account
        </ActionButton>
        <label className="checkbox">
          <input type="checkbox" checked={form.send_invite} onChange={set("send_invite")} />
          Email them an invitation
        </label>
      </div>
    </form>
  );
}
