// One line with a short summary that opens to show the details.
import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { cx } from "../lib/cx";

export default function Disclosure({ title, summary, children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <section className={cx("disclosure", open && "is-open")}>
      <h3 className="disclosure__heading">
        <button type="button" className="disclosure__button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
          <span className="disclosure__title">{title}</span>
          <span className="disclosure__summary">{summary}</span>
          <ChevronDown className="disclosure__chevron" size={18} aria-hidden="true" />
        </button>
      </h3>
      <div id={id} className="disclosure__body" hidden={!open}>
        {open && children}
      </div>
    </section>
  );
}
