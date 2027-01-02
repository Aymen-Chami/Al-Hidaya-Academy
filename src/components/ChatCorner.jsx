// The small chat in the bottom right corner of every page. It keeps the conversation while people move
// between pages, and forgets it when they log out or reload.
import { useEffect, useRef, useState } from "react";
import { MessageCircleQuestionMark, X } from "lucide-react";
import AskBox from "./AskBox";

export default function ChatCorner({ user, notify, navigate }) {
  const [open, setOpen] = useState(false);
  const [log, setLog] = useState([]); // [{ question, answer, answered, used_ai, sent }]
  const buttonRef = useRef(null);
  const panelRef = useRef(null);
  const bodyRef = useRef(null);

  useEffect(() => {
    if (open) panelRef.current?.querySelector("input")?.focus();
  }, [open]);
  useEffect(() => {
    bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight });
  }, [log, open]);

  const close = () => {
    setOpen(false);
    buttonRef.current?.focus();
  };
  const go = (route) => {
    setOpen(false);
    navigate(route);
  };
  return (
    <>
      {open && (
        <section ref={panelRef} className="chat" role="dialog" aria-label="Ask a question" onKeyDown={(e) => e.key === "Escape" && close()}>
          <header className="chat__head">
            <h2>Ask a question</h2>
            <button type="button" className="icon-btn" aria-label="Close" onClick={close}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          <div className="chat__body" ref={bodyRef}>
            <p className="muted">Ask about the school, or how to do something in the portal. The Principal can see questions and who asked. Please don't include private details about a child.</p>
            <AskBox log={log} setLog={setLog} notify={notify} navigate={go} />
          </div>
          <footer className="chat__foot">
            <button type="button" className="btn btn--link" onClick={() => go("guide")}>
              Open the guide
            </button>
            {user.role === "family" && (
              <button type="button" className="btn btn--link" onClick={() => go("messages?new=feedback")}>
                Give the school feedback
              </button>
            )}
          </footer>
        </section>
      )}
      <button ref={buttonRef} type="button" className="chat-button" aria-expanded={open} aria-label={open ? "Close the chat" : "Ask a question"} title="Ask a question" onClick={() => setOpen((o) => !o)}>
        {open ? <X size={24} aria-hidden="true" /> : <MessageCircleQuestionMark size={26} aria-hidden="true" />}
      </button>
    </>
  );
}
