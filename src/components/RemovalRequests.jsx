// Principal: parents who asked to remove a child that has attendance or progress records.
import { useState } from "react";
import { childrenAdminApi } from "../api/endpoints";
import { useAction, useResource } from "../lib/hooks";
import { formatDate, fullName } from "../lib/domain";
import { ActionButton, ConfirmStrip } from "./ui";

export default function RemovalRequests({ notify, onChanged }) {
  const list = useResource(childrenAdminApi.removals, { interval: 30000 });
  const [confirming, setConfirming] = useState(null);
  const { run, busy } = useAction(notify);
  if (!list.data?.length) return null;
  const decide = (r, approve) =>
    run(`removal-${r.student_id}`, () => childrenAdminApi.decideRemoval(r.student_id, approve), {
      success: approve ? `${fullName(r)} was removed.` : `${fullName(r)} was kept.`,
      after: () => {
        setConfirming(null);
        list.reload();
        onChanged?.();
      },
    });
  return (
    <section className="panel section-gap" aria-labelledby="removals-title">
      <h2 id="removals-title" className="panel__title">
        Requests to remove a child
      </h2>
      <p className="panel__subtitle">These children have attendance or progress records, so the parent can't remove them alone. The parent is emailed your decision.</p>
      <ul className="rows">
        {list.data.map((r) => (
          <li key={r.student_id} className="rows__item rows__item--wrap">
            <div className="rows__main">
              <p className="rows__title">{fullName(r)}</p>
              <p className="muted">
                Asked by {r.family_name} ({r.family_email}) on {formatDate(r.requested_at)}
              </p>
            </div>
            <div className="rows__tools">
              <ActionButton className="btn btn--ghost btn--sm" busy={busy === `removal-${r.student_id}` && confirming !== r.student_id} onClick={() => decide(r, false)}>
                Keep the child
              </ActionButton>
              <button type="button" className="btn btn--danger-ghost btn--sm" onClick={() => setConfirming(r.student_id)}>
                Remove
              </button>
            </div>
            {confirming === r.student_id && (
              <div className="rows__form">
                <ConfirmStrip
                  title={`Remove ${fullName(r)} for good?`}
                  body="Their classes, attendance, stars, progress, comments and safety information are deleted. This can't be undone."
                  confirmLabel="Remove for good"
                  busy={busy === `removal-${r.student_id}`}
                  onCancel={() => setConfirming(null)}
                  onConfirm={() => decide(r, true)}
                />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
