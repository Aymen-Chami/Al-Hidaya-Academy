// Principal only: download the enrollment PDF, or start a new school year. The server saves the
// PDF in the same step as the reset, so it can always be downloaded again from the list here.
import { useState } from "react";
import { CalendarSync, Download, RotateCcw } from "lucide-react";
import { yearApi } from "../api/endpoints";
import { useResource } from "../lib/hooks";
import { formatDate, plural } from "../lib/domain";
import { ConfirmStrip } from "./ui";

function download(url) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.append(a);
  a.click();
  a.remove();
}

export default function NewYearPanel({ run, busy, onReset }) {
  const archives = useResource(yearApi.archives, { interval: 0 });
  const [confirming, setConfirming] = useState(false);

  const reset = async () => {
    const archive = await run("year-reset", yearApi.reset, {
      success: "The new year is ready. The enrollment PDF is downloading.",
      after: () => {
        setConfirming(false);
        archives.reload();
        onReset();
      },
    });
    if (archive) download(yearApi.archivePdfUrl(archive.id));
  };

  return (
    <section className="panel year-panel" aria-labelledby="new-year-title">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <CalendarSync size={20} />
        </span>
        <div>
          <h2 id="new-year-title" className="panel__title">
            Start a new school year
          </h2>
          <p className="panel__subtitle">
            Saves the enrollment as a PDF, then takes every student out of their classes and clears the waitlists and attendance. Children, family accounts, classes and
            teachers stay, so families can sign up again.
          </p>
        </div>
      </div>
      <div className="year-panel__actions">
        <a className="btn btn--ghost" href={yearApi.currentPdfUrl} download>
          <Download size={16} aria-hidden="true" />
          Download enrollment PDF
        </a>
        <button type="button" className="btn btn--danger" onClick={() => setConfirming(true)} disabled={confirming}>
          <RotateCcw size={16} aria-hidden="true" />
          Reset all students
        </button>
      </div>
      {confirming && (
        <ConfirmStrip
          title="Reset all students for the new year?"
          body="The enrollment PDF is saved first. Then all enrollments, waitlists and attendance are cleared. Download any quarterly attendance reports you need before this. It can't be undone."
          confirmLabel="Yes, reset"
          cancelLabel="No"
          busy={busy === "year-reset"}
          onCancel={() => setConfirming(false)}
          onConfirm={reset}
        />
      )}
      {archives.data?.length > 0 && (
        <div className="year-panel__archives">
          <h3 className="year-panel__subtitle">Saved enrollment PDFs</h3>
          <ul>
            {archives.data.map((a) => (
              <li key={a.id}>
                <a href={yearApi.archivePdfUrl(a.id)} download>
                  {formatDate(a.created_at)}
                </a>{" "}
                · {plural(a.student_count, "student")}, {plural(a.enrollment_count, "class place")}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
