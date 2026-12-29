// Parents ask common questions and get an answer from what the school has approved. Anything it
// can't answer can go straight to the Principal as a message.
import { useState } from "react";
import { CircleHelp, Send, Sparkles } from "lucide-react";
import { assistantApi, messagesApi } from "../api/endpoints";
import { ActionButton, PageHeader } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction } from "../lib/hooks";

const IDEAS = ["What are the school hours?", "Which classes still have seats?", "How do I register my child?", "How much is tuition?", "How can I pay?"];

export default function AskView({ notify, navigate }) {
  const [log, setLog] = useState([]); // [{ question, answer, answered, used_ai, sent }]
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
    <div className="page">
      <PageHeader eyebrow="Help" icon={CircleHelp} title="Ask a question" description="Quick answers about hours, classes, registration, fees and payments. Please don't include private details about your child here." />
      <section className="panel" aria-label="Questions and answers">
        <ol className="bubbles" aria-live="polite">
          {log.map((x, i) => (
            <li key={i} className="bubble-pair">
              <p className="bubble bubble--mine">{x.question}</p>
              <div className={cx("bubble", !x.answered && "bubble--quiet")}>
                <p className="prewrap">{x.answer}</p>
                {x.used_ai && x.answered && (
                  <p className="muted">
                    <Sparkles size={12} aria-hidden="true" /> Written by AI from the school's information. For anything important, check with the school.
                  </p>
                )}
                {x.sent ? (
                  <button type="button" className="btn btn--link" onClick={() => navigate("messages")}>
                    Sent. See it in Messages
                  </button>
                ) : (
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
            {IDEAS.map((idea) => (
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
      </section>
    </div>
  );
}
