// Conversations. Parents write to their children's teachers or ask the school a question; the
// Principal answers school questions and can follow every teacher conversation and response time.
import { useCallback, useState } from "react";
import { ChevronLeft, Clock, MessageCircle, PenLine, Send } from "lucide-react";
import { messagesApi } from "../api/endpoints";
import { isPrincipal, useAuth } from "../auth/context";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill, Segmented } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction, useResource } from "../lib/hooks";
import { ROLE_LABELS } from "../auth/context";
import { formatDateTime, formatHours, plural } from "../lib/domain";

export default function MessagesView({ notify, onChanged, params }) {
  const { user } = useAuth();
  const principal = isPrincipal(user);
  const [tab, setTab] = useState(params.get("show") === "teachers" ? "teachers" : "mine");
  const [open, setOpen] = useState(null); // thread id, or "new"
  const back = () => {
    setOpen(null);
    onChanged();
  };

  if (open === "new") return <NewThread notify={notify} onBack={back} onSent={setOpen} />;
  if (open) return <Thread id={open} notify={notify} onBack={back} onRead={onChanged} />;
  return (
    <div className="page">
      <PageHeader
        eyebrow="Messages"
        icon={MessageCircle}
        title="Messages"
        description={
          principal
            ? "Questions from parents come to you here. You can also follow teachers' conversations and how quickly they answer."
            : "New messages are also sent to your email. The Principal can read conversations between parents and teachers."
        }
        actions={
          <button type="button" className="btn btn--primary" onClick={() => setOpen("new")}>
            <PenLine size={16} aria-hidden="true" />
            New message
          </button>
        }
      />
      {principal && (
        <div className="page-tabs">
          <Segmented
            label="Show"
            value={tab}
            onChange={setTab}
            options={[
              { value: "mine", label: "My messages" },
              { value: "teachers", label: "Teachers' conversations" },
            ]}
          />
        </div>
      )}
      {tab === "mine" ? <MyThreads onOpen={setOpen} /> : <Oversight onOpen={setOpen} />}
    </div>
  );
}

function MyThreads({ onOpen }) {
  const threads = useResource(messagesApi.threads, { interval: 15000 });
  if (threads.loading) return <LoadingState label="Loading messages…" />;
  if (!threads.data) return <ErrorState error={threads.error} onRetry={threads.reload} />;
  if (threads.data.length === 0) {
    return (
      <EmptyState icon={MessageCircle} title="No messages yet">
        Start one with the New message button.
      </EmptyState>
    );
  }
  return <ThreadList threads={threads.data} onOpen={onOpen} />;
}

function ThreadList({ threads, onOpen }) {
  return (
    <ul className="thread-list">
      {threads.map((t) => (
        <li key={t.id}>
          <button type="button" className={cx("thread", t.unread && "is-unread")} onClick={() => onOpen(t.id)}>
            <span className="thread__main">
              <span className="thread__subject">
                {t.subject}
                {t.unread && <span className="sr-only"> (new)</span>}
              </span>
              <span className="muted">
                {t.starter.name} ({ROLE_LABELS[t.starter.role]}) to {t.to}
              </span>
              <span className="thread__preview">{t.preview}</span>
            </span>
            <span className="rows__end">
              <span className="muted">{formatDateTime(t.last_message_at)}</span>
              {t.waiting_since ? <Pill tone="warning">Waiting for an answer</Pill> : <Pill tone="success">Answered</Pill>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Oversight({ onOpen }) {
  const all = useResource(messagesApi.oversight, { interval: 30000 });
  const [teacher, setTeacher] = useState("");
  if (all.loading) return <LoadingState label="Loading conversations…" />;
  if (!all.data) return <ErrorState error={all.error} onRetry={all.reload} />;
  const { teachers, threads } = all.data;
  if (threads.length === 0) {
    return (
      <EmptyState icon={MessageCircle} title="No conversations yet">
        Messages between parents and teachers appear here.
      </EmptyState>
    );
  }
  return (
    <>
      <section className="panel section-gap" aria-labelledby="response-title">
        <h2 id="response-title" className="panel__title">
          Response times
        </h2>
        <p className="panel__subtitle">Usual time is the middle value of all their answers, measured from the first unanswered message.</p>
        <ul className="rows">
          {teachers.map((t) => (
            <li key={t.id} className="rows__item">
              <div className="rows__main">
                <p className="rows__title">{t.label}</p>
                <p className="muted">
                  {plural(t.conversations, "conversation")} ·{" "}
                  {t.answers > 0 ? `usually answers in ${formatHours(t.typical_hours)}` : "hasn't answered yet"}
                </p>
              </div>
              {t.waiting > 0 ? (
                <Pill tone={t.longest_wait_hours >= 48 ? "danger" : "warning"}>
                  <Clock size={12} aria-hidden="true" />
                  {t.waiting} waiting, longest {formatHours(t.longest_wait_hours)}
                </Pill>
              ) : (
                <Pill tone="success">All answered</Pill>
              )}
            </li>
          ))}
        </ul>
      </section>
      <Field label="Conversations with" className="page-tabs page-tabs--field">
        <select className="input" value={teacher} onChange={(e) => setTeacher(e.target.value)}>
          <option value="">All teachers</option>
          {teachers.map((t) => (
            <option key={t.id} value={t.label}>
              {t.label}
            </option>
          ))}
        </select>
      </Field>
      <ThreadList threads={threads.filter((t) => !teacher || t.to === teacher)} onOpen={onOpen} />
    </>
  );
}

function BackButton({ onClick }) {
  return (
    <button type="button" className="btn btn--ghost btn--sm" onClick={onClick}>
      <ChevronLeft size={16} aria-hidden="true" />
      All messages
    </button>
  );
}

function Thread({ id, notify, onBack, onRead }) {
  const fetcher = useCallback(async () => {
    const thread = await messagesApi.open(id);
    onRead(); // opening it marks it read, so refresh the badge
    return thread;
  }, [id, onRead]);
  const thread = useResource(fetcher, { interval: 15000 });
  const { run, busy } = useAction(notify);
  const [body, setBody] = useState("");
  if (thread.loading) return <LoadingState label="Opening…" />;
  if (!thread.data) return <ErrorState error={thread.error} onRetry={thread.reload} />;
  const t = thread.data;
  return (
    <div className="page">
      <BackButton onClick={onBack} />
      <PageHeader title={t.subject} description={`${t.starter.name} to ${t.to}`} />
      <section className="panel" aria-label="Conversation">
        <ol className="bubbles">
          {t.messages.map((m) => (
            <li key={m.id} className={cx("bubble", m.mine && "bubble--mine")}>
              <p className="prewrap">{m.body}</p>
              <p className="muted">
                {m.mine ? "You" : m.sender}, {formatDateTime(m.created_at)}
              </p>
            </li>
          ))}
        </ol>
        {t.can_reply ? (
          <form
            className="reply"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await run("reply", async () => (await messagesApi.reply(id, body.trim()), true), { after: thread.reload })) setBody("");
            }}
          >
            <textarea className="input" rows={3} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} aria-label="Your reply" placeholder="Write a reply" />
            <ActionButton type="submit" className="btn btn--primary" busy={busy === "reply"} disabled={!body.trim()}>
              <Send size={16} aria-hidden="true" />
              Send
            </ActionButton>
          </form>
        ) : (
          <p className="notice">You're viewing this conversation as Principal. The parent and teacher don't see that you opened it.</p>
        )}
      </section>
    </div>
  );
}

function NewThread({ notify, onBack, onSent }) {
  const { user } = useAuth();
  const recipients = useResource(messagesApi.recipients, { interval: 0 });
  const [to, setTo] = useState(isPrincipal(user) ? "" : "school");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const { run, busy } = useAction(notify);
  const submit = async (e) => {
    e.preventDefault();
    const target = to === "school" ? { kind: "school" } : { kind: "teacher", teacher_id: Number(to) };
    const sent = await run("send", () => messagesApi.start({ ...target, subject: subject.trim(), body: body.trim() }), { success: "Message sent." });
    if (sent) onSent(sent.id);
  };
  return (
    <div className="page">
      <BackButton onClick={onBack} />
      <PageHeader title="New message" description="Write to one teacher, or ask the Principal a question about the school." />
      <form className="panel stack" onSubmit={submit}>
        <Field label="To">
          <select className="input" value={to} required onChange={(e) => setTo(e.target.value)}>
            {isPrincipal(user) ? (
              <option value="" disabled>
                Choose a teacher
              </option>
            ) : (
              <option value="school">The Principal (school questions)</option>
            )}
            {(recipients.data ?? []).map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
                {r.classes ? ` (${r.classes})` : ""}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Subject">
          <input className="input" value={subject} maxLength={120} required onChange={(e) => setSubject(e.target.value)} />
        </Field>
        <Field label="Message">
          <textarea className="input" rows={6} maxLength={4000} value={body} required onChange={(e) => setBody(e.target.value)} />
        </Field>
        <div>
          <ActionButton type="submit" className="btn btn--primary" busy={busy === "send"} disabled={!to || !subject.trim() || !body.trim()}>
            <Send size={16} aria-hidden="true" />
            Send
          </ActionButton>
        </div>
      </form>
    </div>
  );
}
