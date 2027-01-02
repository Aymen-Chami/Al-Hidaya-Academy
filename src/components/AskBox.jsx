// Questions and answers: what the school has approved, put into words by AI when it's connected. Anything
// it can't answer can go straight to the Principal. Used on its own page and in the chat in the corner.
import { useState } from "react";
import { Send, Sparkles } from "lucide-react";
import { assistantApi, messagesApi } from "../api/endpoints";
import { isPrincipal, useAuth } from "../auth/context";
import { ActionButton } from "./ui";
import { cx } from "../lib/cx";
import { useAction } from "../lib/hooks";

const IDEAS = {
  family: ["How do I report an absence?", "What are the school hours?", "How do I register my child?", "How can I pay?", "Where is the report card?"],
  teacher: ["How do I take attendance?", "How do I give stars?", "When is the newsletter due?", "Where do I record my hours?", "How do I answer a parent?"],
  management: ["How do I add a class?", "How do I send an announcement?", "How do I add a holiday?", "How do I add a teacher?"],
  principal: ["How do I move a student to another class?", "How do I record a payment?", "Who hasn't paid?", "How do I send an announcement?", "How do I see who uses the portal?"],
};

export default function AskBox({ log, setLog, notify, navigate }) {
  const { user } = useAuth();
  const [question, setQuestion] = useState("");
  const { run, busy } = useAction(notify);

  const ask = async (text) => {
    const q = text.trim();
    const reply = await run("ask", () => assistantApi.ask(q));
    if (!reply) return;
    setLog((l) => [...l, { question: q, ...reply }]);
    setQuestion("");
  };
  const forward = async (i) => {
    const q = log[i].question;
    const sent = await run(`send-${i}`, () => messagesApi.start({ kind: "school", subject: q.slice(0, 120), body: q }), { success: "Sent to the Principal." });
    if (sent) setLog((l) => l.map((x, n) => (n === i ? { ...x, sent: true } : x)));
  };

  return (
    <div className="ask" aria-label="Questions and answers" role="group">
      <ol className="bubbles" aria-live="polite">
        {log.map((x, i) => (
          <li key={i} className="bubble-pair">
            <p className="bubble bubble--mine">{x.question}</p>
            <div className={cx("bubble", !x.answered && "bubble--quiet")}>
              <p className="prewrap">{x.answer}</p>
              {x.topic && (
                <button type="button" className="btn btn--primary btn--sm" onClick={() => navigate(x.topic.page)}>
                  Open the page
                </button>
              )}
              {x.more.length > 0 && (
                <div className="bubble__more">
                  <p className="muted">{x.answered ? "In the guide:" : "Maybe one of these helps:"}</p>
                  {x.more.map((t) => (
                    <button key={t.id} type="button" className="btn btn--link" onClick={() => navigate(`guide?topic=${t.id}`)}>
                      {t.title}
                    </button>
                  ))}
                </div>
              )}
              {x.used_ai && x.answered && (
                <p className="muted">
                  <Sparkles size={12} aria-hidden="true" /> Written by AI from the school's information. For anything important, check with the school.
                </p>
              )}
              {x.sent ? (
                <button type="button" className="btn btn--link" onClick={() => navigate("messages")}>
                  Sent. See it in Messages
                </button>
              ) : isPrincipal(user) ? null : (
                <ActionButton className="btn btn--ghost btn--sm" busy={busy === `send-${i}`} onClick={() => forward(i)}>
                  {x.answered ? "Not what you needed? Ask the Principal" : "Send to the Principal"}
                </ActionButton>
              )}
            </div>
          </li>
        ))}
      </ol>
      {log.length === 0 && (
        <ul className="idea-list">
          {IDEAS[user.role].map((idea) => (
            <li key={idea}>
              <button type="button" className="btn btn--ghost btn--sm" disabled={busy === "ask"} onClick={() => ask(idea)}>
                {idea}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="inline-form" onSubmit={(e) => (e.preventDefault(), ask(question))}>
        <input className="input" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} aria-label="Your question" placeholder="Type your question" />
        <ActionButton type="submit" className="btn btn--primary" busy={busy === "ask"} disabled={question.trim().length < 2}>
          <Send size={16} aria-hidden="true" />
          Ask
        </ActionButton>
      </form>
    </div>
  );
}
