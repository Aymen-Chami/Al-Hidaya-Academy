// School-wide announcements. Management and the Principal post; everyone reads the ones for them.
import { useState } from "react";
import { Megaphone, Send } from "lucide-react";
import { announcementsApi } from "../api/endpoints";
import { isAdmin, useAuth } from "../auth/context";
import { ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { formatDateTime } from "../lib/domain";

const AUDIENCES = { families: "Families", staff: "Teachers and staff", everyone: "Everyone" };

export default function AnnouncementsView({ notify }) {
  const { user } = useAuth();
  const admin = isAdmin(user);
  const list = useResource(announcementsApi.list, { interval: 60000 });
  return (
    <div className="page">
      <PageHeader eyebrow="School" icon={Megaphone} title="Announcements" description={admin ? "Closures, events and reminders. Each one is shown here and emailed to everyone it's for." : "News from the school. You also get each one by email."} />
      {admin && <NewAnnouncement notify={notify} onPosted={list.reload} />}
      {list.loading ? (
        <LoadingState label="Loading announcements…" />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.length === 0 ? (
        <EmptyState icon={Megaphone} title="No announcements yet" />
      ) : (
        <div className="stack">
          {list.data.map((a) => (
            <article key={a.id} className="panel">
              <div className="report__bar">
                <h2 className="panel__title">{a.title}</h2>
                {admin && <Pill>{AUDIENCES[a.audience]}</Pill>}
              </div>
              <p className="muted">{formatDateTime(a.created_at)}</p>
              <p className="prewrap section-gap--sm">{a.body}</p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

function NewAnnouncement({ notify, onPosted }) {
  const counts = useResource(announcementsApi.audiences, { interval: 0 });
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [audience, setAudience] = useState("families");
  const [confirming, setConfirming] = useState(false);
  const { run, busy } = useAction(notify);
  const n = counts.data?.[audience];
  const post = async () => {
    const sent = await run("post", () => announcementsApi.post({ title: title.trim(), body: body.trim(), audience }), { success: "Announcement sent.", after: onPosted });
    setConfirming(false);
    if (sent) {
      setTitle("");
      setBody("");
    }
  };
  return (
    <form className="panel stack section-gap" onSubmit={(e) => (e.preventDefault(), setConfirming(true))}>
      <Field label="Title">
        <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="No school this Sunday" />
      </Field>
      <Field label="Message">
        <textarea className="input" rows={5} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <Field label="Send to">
        <select className="input" value={audience} onChange={(e) => setAudience(e.target.value)}>
          {Object.entries(AUDIENCES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
              {counts.data ? ` (${counts.data[value]})` : ""}
            </option>
          ))}
        </select>
      </Field>
      {confirming ? (
        <ConfirmStrip
          title={n == null ? "Send this announcement?" : `Email this to ${n} ${n === 1 ? "person" : "people"}?`}
          icon={Send}
          tone="info"
          body="Emails can't be taken back."
          confirmLabel="Send"
          busy={busy === "post"}
          onCancel={() => setConfirming(false)}
          onConfirm={post}
        />
      ) : (
        <div>
          <button type="submit" className="btn btn--primary" disabled={!title.trim() || !body.trim()}>
            <Send size={16} aria-hidden="true" />
            Send…
          </button>
        </div>
      )}
    </form>
  );
}
