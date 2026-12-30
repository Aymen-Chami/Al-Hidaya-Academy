// Principal: the details visitors see on the front page.
import { useState } from "react";
import { Globe } from "lucide-react";
import { schoolInfoApi } from "../api/endpoints";
import { ActionButton, ErrorState, Field, LoadingState, PageHeader } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";

export default function FrontPageView({ notify }) {
  const info = useResource(schoolInfoApi.get, { interval: 0 });
  return (
    <div className="page">
      <PageHeader eyebrow="School" icon={Globe} title="Front page" description="Anyone can see these details, without logging in. Whatever you leave empty isn't shown." />
      {info.loading ? <LoadingState label="Loading…" /> : !info.data ? <ErrorState error={info.error} onRetry={info.reload} /> : <InfoForm saved={info.data} notify={notify} />}
    </div>
  );
}

function InfoForm({ saved, notify }) {
  const [f, setF] = useState(saved);
  const { run, busy } = useAction(notify);
  const bind = (key) => ({ value: f[key], maxLength: 500, rows: 3, className: "input", onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  return (
    <form className="panel stack" onSubmit={(e) => (e.preventDefault(), run("save", () => schoolInfoApi.save(f), { success: "Front page saved." }))}>
      <Field label="Class times" optional>
        <textarea {...bind("class_times")} />
      </Field>
      <Field label="Address" optional>
        <textarea {...bind("address")} />
      </Field>
      <Field label="Contact" optional hint="A school phone number or email, not a personal one.">
        <textarea {...bind("contact")} />
      </Field>
      <div>
        <ActionButton type="submit" className="btn btn--primary" busy={busy === "save"}>
          Save
        </ActionButton>
      </div>
    </form>
  );
}
