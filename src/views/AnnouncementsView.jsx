// Announcements. Management and the Principal write to the school or to one class, teachers to the
// families of their own classes. Each is emailed once; correcting one changes only what's shown here.
import { useState } from "react";
import { MailCheck, Megaphone, Pencil, Plus, Send, Trash2 } from "lucide-react";
import { announcementsApi } from "../api/endpoints";
import { isAdmin, isTeacher, useAuth } from "../auth/context";
import FormattedText from "../components/FormattedText";
import RichTextField from "../components/RichTextField";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDateTime, periodLabel } from "../lib/domain";

const AUDIENCES = { families: "Families", staff: "Teachers and staff", everyone: "Everyone" };

export default function AnnouncementsView({ notify, params }) {
  const { user } = useAuth();
  const admin = isAdmin(user);
  const canPost = admin || isTeacher(user);
  const list = useResource(announcementsApi.list, { interval: 60000 });
  const [writing, setWriting] = useState(params.has("new"));
  return (
    <div className="page">
      <PageHeader
        eyebrow="School"
        icon={Megaphone}
        title="Announcements"
        description={admin ? "Each one is shown here and emailed to everyone it's for." : canPost ? "News from the school, and what you write to your classes' families." : "You also get each one by email."}
        actions={
          canPost && (
            <button type="button" className={writing ? "btn btn--ghost" : "btn btn--primary"} aria-expanded={writing} onClick={() => setWriting((w) => !w)}>
              {!writing && <Plus size={16} aria-hidden="true" />}
              {writing ? "Close" : "New announcement"}
            </button>
          )
        }
      />
      {canPost && writing && (
        <NewAnnouncement
          notify={notify}
          onPosted={() => {
            setWriting(false);
            list.reload();
          }}
        />
      )}
      {list.loading ? (
        <LoadingState label="Loading announcements…" />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.length === 0 ? (
        <EmptyState icon={Megaphone} title="No announcements yet" />
      ) : (
        <div className="stack">
          {list.data.map((a) => (
            <Announcement key={a.id} announcement={a} showAudience={admin} notify={notify} reload={list.reload} />
          ))}
        </div>
      )}
    </div>
  );
}

function Announcement({ announcement: a, showAudience, notify, reload }) {
  const [mode, setMode] = useState(null); // "edit" | "remove"
  const { run, busy } = useAction(notify);
  if (mode === "edit") {
    return (
      <EditAnnouncement
        announcement={a}
        busy={busy === "edit"}
        onCancel={() => setMode(null)}
        onSubmit={async (fields) => {
          const ok = await run("edit", async () => (await announcementsApi.edit(a.id, fields), true), { success: "Saved.", after: reload });
          if (ok) setMode(null);
        }}
      />
    );
  }
  const target = a.class_name ?? (showAudience && AUDIENCES[a.audience]);
  return (
    <article className="panel">
      <div className="report__bar">
        <h2 className="panel__title">{a.title}</h2>
        {target && <Pill tone={a.class_name ? "info" : "neutral"}>{target}</Pill>}
        {a.can_edit && (
          <div className="announcement__tools">
            <button type="button" className="icon-btn" aria-label={`Correct “${a.title}”`} title="Correct" onClick={() => setMode("edit")}>
              <Pencil size={16} aria-hidden="true" />
            </button>
            <button type="button" className="icon-btn icon-btn--danger" aria-label={`Remove “${a.title}”`} title="Remove" onClick={() => setMode("remove")}>
              <Trash2 size={16} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
      <p className="muted">
        {[a.sender, formatDateTime(a.created_at), a.updated_at && `corrected ${formatDateTime(a.updated_at)}`].filter(Boolean).join(" · ")}
      </p>
      <div className="section-gap--sm">
        <FormattedText text={a.body} />
      </div>
      {mode === "remove" && (
        <ConfirmStrip
          title={`Remove “${a.title}”?`}
          body="It disappears from the app for everyone. The email that was already sent can't be taken back."
          confirmLabel="Remove"
          busy={busy === "remove"}
          onCancel={() => setMode(null)}
          onConfirm={() => run("remove", () => announcementsApi.remove(a.id), { success: "Announcement removed.", after: reload })}
        />
      )}
    </article>
  );
}

function EditAnnouncement({ announcement: a, busy, onSubmit, onCancel }) {
  const [title, setTitle] = useState(a.title);
  const [body, setBody] = useState(a.body);
  return (
    <form className="panel stack" onSubmit={(e) => (e.preventDefault(), onSubmit({ title: title.trim(), body: body.trim() }))}>
      <Fields {...{ title, setTitle, body, setBody }} />
      <p className="muted">This corrects what people see in the app. No new email is sent.</p>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!title.trim() || !body.trim()}>
          Save
        </ActionButton>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Fields({ title, setTitle, body, setBody }) {
  return (
    <>
      <Field label="Title">
        <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <RichTextField title={title} value={body} onChange={setBody} maxLength={4000} />
    </>
  );
}

function NewAnnouncement({ notify, onPosted }) {
  const { user } = useAuth();
  const choices = useResource(announcementsApi.audiences, { interval: 0 });
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [picked, setPicked] = useState(null); // "families", … or "class-4"
  const [confirming, setConfirming] = useState(false);
  const { run, busy } = useAction(notify);
  if (choices.loading) return <LoadingState label="Loading…" />;
  if (!choices.data) return <ErrorState error={choices.error} onRetry={choices.reload} />;

  const school = Object.entries(AUDIENCES)
    .filter(([value]) => choices.data[value] !== null)
    .map(([value, label]) => ({ value, label, count: choices.data[value], fields: { audience: value } }));
  const classes = choices.data.classes.map((c) => ({ value: `class-${c.id}`, label: `${c.name}, ${periodLabel(c.period)}`, count: c.families, fields: { class_id: c.id } }));
  const all = [...school, ...classes];
  if (all.length === 0) {
    return (
      <EmptyState size="compact" icon={Megaphone} title="No class yet">
        Once you teach a class, you can write to its families here.
      </EmptyState>
    );
  }
  const target = all.find((o) => o.value === picked) ?? all[0];
  const options = (list) =>
    list.map((o) => (
      <option key={o.value} value={o.value}>
        {o.label} ({o.count})
      </option>
    ));

  const post = async () => {
    const sent = await run("post", () => announcementsApi.post({ title: title.trim(), body: body.trim(), ...target.fields }), { success: "Announcement sent." });
    setConfirming(false);
    if (sent) onPosted();
  };
  return (
    <form className="panel stack section-gap" onSubmit={(e) => (e.preventDefault(), setConfirming(true))}>
      <Field label="Send to" hint={target.count === 0 ? "No one here gets email yet: a class needs approved children with parent accounts." : undefined}>
        <select className="input" value={target.value} onChange={(e) => (setPicked(e.target.value), setConfirming(false))}>
          {school.length > 0 && <optgroup label="The school">{options(school)}</optgroup>}
          {classes.length > 0 && <optgroup label="Families of one class">{options(classes)}</optgroup>}
        </select>
      </Field>
      <Fields {...{ title, setTitle, body, setBody }} />
      {confirming ? (
        <ConfirmStrip
          title={`Email this to ${target.count} ${target.count === 1 ? "person" : "people"} (${target.label})?`}
          icon={Send}
          tone="info"
          body="You can correct it in the app later, but the email can't be taken back."
          confirmLabel="Send"
          busy={busy === "post"}
          onCancel={() => setConfirming(false)}
          onConfirm={post}
        />
      ) : (
        <div className="inline-form">
          <button type="submit" className="btn btn--primary" disabled={!title.trim() || !body.trim() || target.count === 0}>
            <Send size={16} aria-hidden="true" />
            Send…
          </button>
          <ActionButton className="btn btn--ghost" busy={busy === "test"} disabled={!title.trim() || !body.trim()} onClick={() => run("test", () => announcementsApi.test({ title: title.trim(), body: body.trim() }), { success: `Sent to ${user.email} only.` })}>
            <MailCheck size={16} aria-hidden="true" />
            Email me a test
          </ActionButton>
        </div>
      )}
    </form>
  );
}
