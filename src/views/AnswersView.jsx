// Principal: the approved answers the assistant works from, and what people have been asking.
import { useState } from "react";
import { CircleHelp, Pencil, Plus, Trash2 } from "lucide-react";
import { assistantApi } from "../api/endpoints";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill, Segmented } from "../components/ui";
import { ROLE_LABELS } from "../auth/context";
import { useAction, useResource } from "../lib/hooks";
import { formatDateTime, plural } from "../lib/domain";

export default function AnswersView({ notify }) {
  const page = useResource(assistantApi.manage, { interval: 0 });
  const [editing, setEditing] = useState(null); // an answer, or { question, answer } for a new one
  const [removing, setRemoving] = useState(null);
  const [tab, setTab] = useState("answers");
  const { run, busy } = useAction(notify);
  if (page.loading) return <LoadingState label="Loading answers…" />;
  if (!page.data) return <ErrorState error={page.error} onRetry={page.reload} />;
  const { answers, asked, ai_connected: ai } = page.data;
  const edit = (a) => {
    setEditing(a);
    window.scrollTo({ top: 0 });
  };

  return (
    <div className="page">
      <PageHeader
        eyebrow="Principal"
        icon={CircleHelp}
        title="Questions and answers"
        description="The chat answers from your list and from the guide. Anything else is offered to you as a message."
        actions={
          <button type="button" className="btn btn--primary" onClick={() => edit({ question: "", answer: "" })}>
            <Plus size={16} aria-hidden="true" />
            Add an answer
          </button>
        }
      />
      <p className="notice">
        {ai ? "AI is connected: it reads this information and writes a reply to each question." : "AI isn't connected yet, so people get the closest answer from your list or the guide. Add an OpenAI API key on the server to turn it on."}
      </p>
      {editing && (
        <AnswerForm
          key={editing.id ?? editing.question}
          value={editing}
          busy={busy === "save"}
          onCancel={() => setEditing(null)}
          onSubmit={async (fields) => {
            const save = async () => (await (editing.id ? assistantApi.updateAnswer(editing.id, fields) : assistantApi.addAnswer(fields)), true);
            if (await run("save", save, { success: "Answer saved.", after: page.reload })) setEditing(null);
          }}
        />
      )}
      <div className="page-tabs">
        <Segmented label="Show" options={[{ value: "answers", label: "My answers" }, { value: "asked", label: "What people asked" }]} value={tab} onChange={setTab} />
      </div>
      {tab === "asked" && <Asked {...{ asked, run, busy }} reload={page.reload} onAnswer={(q) => edit({ question: q.question.slice(0, 200), answer: "" })} />}
      {tab === "answers" && (
        <section className="panel section-gap" aria-label="Approved answers">
          {answers.length === 0 && (
            <EmptyState size="compact" icon={CircleHelp} title="No answers yet">
              Start with hours, curriculum, registration, fees and ways to pay.
            </EmptyState>
          )}
          <ul className="rows">
            {answers.map((a) => (
              <li key={a.id} className="rows__item rows__item--wrap">
                <div className="rows__main">
                  <p className="rows__title">
                    {a.question} {!a.published && <Pill tone="draft">Hidden</Pill>}
                  </p>
                  <p className="prewrap muted">{a.answer}</p>
                </div>
                <button type="button" className="icon-btn" onClick={() => edit(a)} aria-label={`Edit: ${a.question}`}>
                  <Pencil size={16} />
                </button>
                <button type="button" className="icon-btn icon-btn--danger" onClick={() => setRemoving(a.id)} aria-label={`Delete: ${a.question}`}>
                  <Trash2 size={16} />
                </button>
                {removing === a.id && (
                  <div className="rows__form">
                    <ConfirmStrip
                      title="Delete this answer?"
                      busy={busy === "delete"}
                      onCancel={() => setRemoving(null)}
                      onConfirm={() => run("delete", () => assistantApi.removeAnswer(a.id), { after: () => (setRemoving(null), page.reload()) })}
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

const WHO = [
  { value: "all", label: "Everyone" },
  { value: "family", label: "Parents" },
  { value: "teacher", label: "Teachers" },
  { value: "open", label: "Open" },
];

const CLEAR = {
  30: { label: "Older than 30 days", title: "Remove all questions older than 30 days?" },
  90: { label: "Older than 90 days", title: "Remove all questions older than 90 days?" },
  0: { label: "All of them", title: "Remove every question?" },
};

function Asked({ asked, run, busy, reload, onAnswer }) {
  const [clearing, setClearing] = useState(null); // days
  const clear = () =>
    run("clear", () => assistantApi.removeOldQuestions(clearing), {
      success: ({ removed }) => (removed === 0 ? "There were none that old." : `${plural(removed, "question")} removed.`),
      after: () => (setClearing(null), reload()),
    });
  const [who, setWho] = useState("all");
  const shown = asked.filter((q) => who === "all" || (who === "open" ? !q.answered : q.by?.role === who));
  return (
    <section className="panel" aria-labelledby="asked-title">
      <h2 id="asked-title" className="panel__title">
        What people asked
      </h2>
      <p className="panel__subtitle">The last 100 questions in the chat, newest first. Only you see this. Questions from before names were kept don't show one.</p>
      <div className="asked-filter">
        <Segmented label="Questions from" options={WHO} value={who} onChange={setWho} />
      </div>
      {shown.length === 0 && <p className="muted section-gap--sm">No questions here.</p>}
      {asked.length > 0 && clearing === null && (
        <select className="input input--sm asked-clear" aria-label="Remove old questions" value="" onChange={(e) => setClearing(Number(e.target.value))}>
          <option value="" disabled>
            Remove old questions…
          </option>
          {["30", "90", "0"].map((days) => (
            <option key={days} value={days}>
              {CLEAR[days].label}
            </option>
          ))}
        </select>
      )}
      {clearing !== null && (
        <ConfirmStrip title={CLEAR[clearing].title} body="They can't be brought back. Your answers stay as they are." confirmLabel="Remove" busy={busy === "clear"} onCancel={() => setClearing(null)} onConfirm={clear} />
      )}
      <ul className="rows">
        {shown.map((q) => (
          <li key={q.id} className="rows__item">
            <div className="rows__main">
              <p className="rows__title">{q.question}</p>
              <p className="muted">{[q.by && `${q.by.name}, ${ROLE_LABELS[q.by.role].toLowerCase()}`, formatDateTime(q.created_at)].filter(Boolean).join(" · ")}</p>
              {q.answered && (
                <details className="names">
                  <summary>The answer they got</summary>
                  <p className="prewrap">{q.answer}</p>
                </details>
              )}
            </div>
            {q.answered ? (
              <Pill tone="success">Answered</Pill>
            ) : (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => onAnswer(q)}>
                Add an answer
              </button>
            )}
            <ActionButton className="icon-btn icon-btn--danger" busy={busy === `question-${q.id}`} aria-label={`Remove the question: ${q.question}`} title="Remove" onClick={() => run(`question-${q.id}`, () => assistantApi.removeQuestion(q.id), { success: "Question removed.", after: reload })}>
              <Trash2 size={16} aria-hidden="true" />
            </ActionButton>
          </li>
        ))}
      </ul>
    </section>
  );
}

function AnswerForm({ value, busy, onSubmit, onCancel }) {
  const [question, setQuestion] = useState(value.question);
  const [answer, setAnswer] = useState(value.answer);
  const [published, setPublished] = useState(value.published ?? true);
  return (
    <form className="panel stack section-gap" onSubmit={(e) => (e.preventDefault(), onSubmit({ question: question.trim(), answer: answer.trim(), published }))}>
      <Field label="Question">
        <input className="input" value={question} maxLength={200} onChange={(e) => setQuestion(e.target.value)} autoFocus />
      </Field>
      <Field label="Answer">
        <textarea className="input" rows={4} maxLength={4000} value={answer} onChange={(e) => setAnswer(e.target.value)} />
      </Field>
      <label className="check">
        <input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)} />
        Use this answer
      </label>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!question.trim() || !answer.trim()}>
          Save
        </ActionButton>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
