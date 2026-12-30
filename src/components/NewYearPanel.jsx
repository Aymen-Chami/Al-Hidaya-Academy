// Principal only: download the student list, upload one, or start a new school year. The server saves
// a PDF and an Excel copy in the same step as the reset, so they can always be downloaded again here.
import { useState } from "react";
import { CalendarSync, FileSpreadsheet, FileText, FileUp, RotateCcw } from "lucide-react";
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

export default function NewYearPanel({ run, busy, onReset, navigate }) {
  const archives = useResource(yearApi.archives, { interval: 0 });
  const [confirming, setConfirming] = useState(false);

  const reset = async () => {
    const archive = await run("year-reset", yearApi.reset, {
      success: "The new year is ready. The Excel copy is downloading, and the PDF is saved in the list below.",
      after: () => {
        setConfirming(false);
        archives.reload();
        onReset();
      },
    });
    if (archive) download(yearApi.archiveExcelUrl(archive.id));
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
            Saves the student list as Excel and PDF, then takes every student out of their classes and clears the waitlists and attendance. Children, family accounts, classes and
            teachers stay, so families can sign up again.
          </p>
        </div>
      </div>
      <div className="year-panel__actions">
        <a className="btn btn--ghost" href={yearApi.currentExcelUrl} download>
          <FileSpreadsheet size={16} aria-hidden="true" />
          Download Excel
        </a>
        <a className="btn btn--ghost" href={yearApi.currentPdfUrl} download>
          <FileText size={16} aria-hidden="true" />
          Download PDF
        </a>
        <button type="button" className="btn btn--ghost" onClick={() => navigate("import")}>
          <FileUp size={16} aria-hidden="true" />
          Upload from Excel
        </button>
        <button type="button" className="btn btn--danger" onClick={() => setConfirming(true)} disabled={confirming}>
          <RotateCcw size={16} aria-hidden="true" />
          Reset all students
        </button>
      </div>
      {confirming && (
        <ConfirmStrip
          title="Reset all students for the new year?"
          body="An Excel and a PDF copy are saved first. Then all enrollments, waitlists and attendance are cleared. Download any quarterly attendance reports you need before this. It can't be undone."
          confirmLabel="Yes, reset"
          cancelLabel="No"
          busy={busy === "year-reset"}
          onCancel={() => setConfirming(false)}
          onConfirm={reset}
        />
      )}
      <div className="year-panel__archives">
        <h3 className="year-panel__subtitle">After the reset, set these for the new year</h3>
        <ul>
          <li>
            <span>First and last day of school, and days off:</span>
            <button type="button" className="btn btn--link" onClick={() => navigate("calendar")}>
              Calendar
            </button>
          </li>
          <li>
            <span>First and last month billed. Without this, families get no new bills:</span>
            <button type="button" className="btn btn--link" onClick={() => navigate("payments")}>
              Payments
            </button>
          </li>
        </ul>
      </div>
      {archives.data?.length > 0 && (
        <div className="year-panel__archives">
          <h3 className="year-panel__subtitle">Previous years</h3>
          <ul>
            {archives.data.map((a) => (
              <li key={a.id}>
                <span>
                  Saved {formatDate(a.created_at)} · {plural(a.student_count, "student")}, {plural(a.enrollment_count, "class place")}
                </span>
                {a.has_excel && (
                  <a href={yearApi.archiveExcelUrl(a.id)} download aria-label={`Excel saved ${formatDate(a.created_at)}`}>
                    Excel
                  </a>
                )}
                <a href={yearApi.archivePdfUrl(a.id)} download aria-label={`PDF saved ${formatDate(a.created_at)}`}>
                  PDF
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
