// On Home until it's dismissed on this device: where the guide is, for people who are new.
import { useState } from "react";
import { BookOpenCheck } from "lucide-react";

const read = (key) => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // private windows may not allow it
  }
};

export default function WelcomeGuide({ user, navigate }) {
  const key = `guide-seen-${user.id}`;
  const [seen, setSeen] = useState(() => read(key) !== null);
  if (seen) return null;
  const done = () => {
    try {
      localStorage.setItem(key, "1");
    } catch {
      // It shows again next time.
    }
    setSeen(true);
  };
  return (
    <section className="panel welcome-guide home-grid__wide" aria-labelledby="welcome-title">
      <BookOpenCheck size={28} aria-hidden="true" />
      <div>
        <h2 id="welcome-title" className="panel__title">
          New here?
        </h2>
        <p>The guide shows how to do everything, in short steps. You find it again under your name at the top right.</p>
      </div>
      <div className="inline-form">
        <button type="button" className="btn btn--primary" onClick={() => (done(), navigate("guide"))}>
          Show me how
        </button>
        <button type="button" className="btn btn--ghost" onClick={done}>
          Not now
        </button>
      </div>
    </section>
  );
}
