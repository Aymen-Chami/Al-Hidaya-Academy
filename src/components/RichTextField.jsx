// A message box with formatting buttons and a picture of how the email will look. The buttons write simple
// marks into the text (see lib/richText.js), so it also works to type them.
import { useId, useRef, useState } from "react";
import { Bold, Heading, Link, List, ListOrdered } from "lucide-react";
import crestLogo from "../assets/crest.png";
import FormattedText from "./FormattedText";
import { Field } from "./ui";

const TOOLS = [
  ["bold", "Bold", Bold],
  ["h", "Heading", Heading],
  ["ul", "Bulleted list", List],
  ["ol", "Numbered list", ListOrdered],
  ["link", "Link", Link],
];

export default function RichTextField({ title, value, onChange, maxLength }) {
  const id = useId();
  const ref = useRef(null);
  const [link, setLink] = useState(null); // { start, end, words, url } while adding one

  // Puts `text` where start..end was, and selects from..to inside it.
  const replace = (start, end, text, from = text.length, to = from) => {
    onChange((value.slice(0, start) + text + value.slice(end)).slice(0, maxLength));
    requestAnimationFrame(() => {
      ref.current?.focus();
      ref.current?.setSelectionRange(start + from, start + to);
    });
  };
  const selection = () => [ref.current.selectionStart, ref.current.selectionEnd];

  const bold = () => {
    const [start, end] = selection();
    const picked = value.slice(start, end);
    const inner = picked.trim();
    if (/^\*\*[^\n]+\*\*$/.test(inner)) return replace(start, end, picked.replace(inner, inner.slice(2, -2)), 0, picked.length - 4);
    if (!inner) return replace(start, end, "**bold text**", 2, 11);
    // Bold stays within a line, so each line gets its own.
    const text = picked.replace(/^([ \t]*(?:(?:##|[-\u2022]|\d{1,3}[.)])\s+)?)(\S.*?)([ \t]*)$/gm, "$1**$2**$3");
    replace(start, end, text, 0, text.length);
  };
  // Turns the lines the cursor is on into headings or list items, or back.
  const lines = (kind) => {
    const [start, end] = selection();
    const from = value.lastIndexOf("\n", start - 1) + 1;
    const next = value.indexOf("\n", Math.max(end - (end > start ? 1 : 0), from));
    const to = next < 0 ? value.length : next;
    const mark = { h: /^##\s+/, ul: /^[-\u2022]\s+/, ol: /^\d{1,3}[.)]\s+/ };
    const current = value.slice(from, to).split("\n");
    const filled = current.filter((l) => l.trim());
    const undo = filled.length > 0 && filled.every((l) => mark[kind].test(l));
    let n = 0;
    const text = current
      .map((l) => {
        if (!l.trim() && current.length > 1) return l;
        const bare = Object.values(mark).reduce((s, m) => s.replace(m, ""), l.trimStart());
        return undo ? bare : { h: "## ", ul: "- ", ol: `${(n += 1)}. ` }[kind] + bare;
      })
      .join("\n");
    replace(from, to, text);
  };
  const startLink = () => {
    const [start, end] = selection();
    const words = value.slice(start, end).replace(/[[\]\n]/g, " ").trim();
    setLink(/^https?:/.test(words) ? { start, end, words: "", url: words } : { start, end, words, url: "" });
  };
  const url = link?.url.trim() ?? "";
  const address = /^(https?:\/\/|mailto:)/i.test(url) ? url : url.includes("@") ? `mailto:${url}` : `https://${url}`;
  const valid = /^\S+[.@]\S+$/.test(url);
  const addLink = () => {
    if (!valid) return;
    const safe = address.replaceAll("(", "%28").replaceAll(")", "%29");
    replace(link.start, link.end, `[${link.words.replace(/[[\]]/g, " ").trim() || url}](${safe})`);
    setLink(null);
  };
  const linkKeys = (e) => {
    if (e.key === "Enter") {
      e.preventDefault(); // it would send the form around it
      addLink();
    }
    if (e.key === "Escape") setLink(null);
  };

  const format = (tool) => {
    if (tool === "bold") bold();
    else if (tool === "link") startLink();
    else lines(tool);
  };
  return (
    <>
      <div className="field">
        <label className="field__label" htmlFor={id}>
          Message
        </label>
        <div className="rich">
          <div className="rich__tools" role="group" aria-label="Formatting">
            {TOOLS.map(([tool, label, Icon]) => (
              <button key={label} type="button" className="icon-btn" aria-label={label} title={label} onMouseDown={(e) => e.preventDefault()} onClick={() => format(tool)}>
                <Icon size={18} aria-hidden="true" />
              </button>
            ))}
          </div>
          <textarea
            ref={ref}
            id={id}
            className="input"
            dir="auto"
            rows={8}
            maxLength={maxLength}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
                e.preventDefault();
                bold();
              }
            }}
          />
        </div>
      </div>
      {link && (
        <div className="rich__link" role="group" aria-label="Add a link">
          <Field label="Words to show" optional>
            <input className="input" value={link.words} maxLength={120} onKeyDown={linkKeys} onChange={(e) => setLink({ ...link, words: e.target.value })} placeholder="Register here" />
          </Field>
          <Field label="Web or email address">
            <input className="input" value={link.url} maxLength={500} autoFocus onKeyDown={linkKeys} onChange={(e) => setLink({ ...link, url: e.target.value })} placeholder="alhidayahacademy.com" />
          </Field>
          <div className="inline-form">
            <button type="button" className="btn btn--primary btn--sm" disabled={!valid} onClick={addLink}>
              Add link
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setLink(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {value.trim() && (
        <section className="mail" aria-label="Preview">
          <p className="mail__label">Preview</p>
          <div className="mail__head">
            <img src={crestLogo} alt="" width="776" height="294" />
          </div>
          <div className="mail__body">
            {title.trim() && (
              <h2 className="panel__title" dir="auto">
                {title}
              </h2>
            )}
            <FormattedText text={value} />
          </div>
        </section>
      )}
    </>
  );
}
