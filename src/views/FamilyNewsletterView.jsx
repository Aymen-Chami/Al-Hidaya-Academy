// What a family's children covered in class, newest Sunday first.
import { Newspaper } from "lucide-react";
import { newsletterApi } from "../api/endpoints";
import { EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { useResource } from "../lib/hooks";
import { formatDay, periodLabel } from "../lib/domain";
import { NewsletterText } from "./NewsletterView";

export default function FamilyNewsletterView() {
  const mine = useResource(newsletterApi.mine, { interval: 0 });
  if (mine.loading) return <LoadingState label="Loading newsletters…" />;
  if (!mine.data) return <ErrorState error={mine.error} onRetry={mine.reload} />;
  const sundays = [...new Set(mine.data.map((n) => n.sunday))];
  return (
    <div className="page">
      <PageHeader eyebrow="Family" icon={Newspaper} title="Newsletter" description="What your children covered in class each Sunday." />
      {sundays.length === 0 && (
        <EmptyState icon={Newspaper} title="No newsletters yet">
          Each teacher's note appears here after Sunday's class.
        </EmptyState>
      )}
      <div className="stack">
        {sundays.map((s) => (
          <section key={s} className="panel" aria-label={formatDay(s)}>
            <h2 className="panel__title">{formatDay(s, { weekday: "long", month: "long", day: "numeric" })}</h2>
            <ul className="rows">
              {mine.data
                .filter((n) => n.sunday === s)
                .map((n) => (
                  <li key={n.id} className="rows__item">
                    <div className="rows__main">
                      <p className="rows__title">{n.class_name}</p>
                      <p className="muted">{[periodLabel(n.period), n.teacher].filter(Boolean).join(" · ")}</p>
                      <NewsletterText covered={n.covered} homework={n.homework} />
                    </div>
                  </li>
                ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
