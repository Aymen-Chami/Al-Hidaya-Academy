// The question box as a page of its own, for links to it. The same chat is in the corner of every page.
import { useState } from "react";
import { CircleHelp } from "lucide-react";
import AskBox from "../components/AskBox";
import { PageHeader } from "../components/ui";

export default function AskView({ notify, navigate }) {
  const [log, setLog] = useState([]);
  return (
    <div className="page">
      <PageHeader eyebrow="Help" icon={CircleHelp} title="Ask a question" description="Quick answers about the school, and how to do things in the portal. The Principal can see questions and who asked. Please don't include private details about a child here." />
      <section className="panel">
        <AskBox log={log} setLog={setLog} notify={notify} navigate={navigate} />
      </section>
    </div>
  );
}
