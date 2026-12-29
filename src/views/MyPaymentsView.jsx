// A family's tuition: what's owed, what's been paid, and how to pay. The school records payments.
import { CreditCard } from "lucide-react";
import { tuitionApi } from "../api/endpoints";
import { EmptyState, ErrorState, LoadingState, PageHeader, Pill } from "../components/ui";
import { useResource } from "../lib/hooks";
import { CHARGE_STATUS, PAYMENT_METHODS, formatDay, plural, usd } from "../lib/domain";

export default function MyPaymentsView() {
  const mine = useResource(tuitionApi.mine, { interval: 30000 });
  if (mine.loading) return <LoadingState label="Loading your payments…" />;
  if (!mine.data) return <ErrorState error={mine.error} onRetry={mine.reload} />;
  const { charges, instructions } = mine.data;
  const owed = charges.reduce((sum, c) => sum + c.balance_cents, 0);

  return (
    <div className="page">
      <PageHeader eyebrow="Family" icon={CreditCard} title="Payments" description="Your Sunday School tuition. The school records each payment after receiving it." />
      {charges.length === 0 ? (
        <EmptyState icon={CreditCard} title="Nothing to pay right now">
          Tuition appears here once your child's class is approved.
        </EmptyState>
      ) : (
        <>
          <section className="panel section-gap" aria-label="Balance">
            <p className="muted">You owe</p>
            <p className="big-number">{usd(owed)}</p>
            {instructions && owed > 0 && (
              <>
                <h2 className="tool__title">How to pay</h2>
                <p className="prewrap">{instructions}</p>
              </>
            )}
          </section>
          <section className="panel" aria-label="All charges">
            <ul className="rows">
              {charges.map((c) => (
                <li key={c.id} className="rows__item">
                  <div className="rows__main">
                    <p className="rows__title">{c.label}</p>
                    <p className="muted">
                      {plural(c.children, "child", "ren")} · due {formatDay(c.due_date)}
                    </p>
                    {c.payments.map((p) => (
                      <p key={p.id} className="muted">
                        Paid {usd(p.amount_cents)} by {PAYMENT_METHODS[p.method]} on {formatDay(p.paid_on)}
                      </p>
                    ))}
                  </div>
                  <div className="rows__end">
                    <strong>{usd(c.amount_cents)}</strong>
                    <Pill tone={CHARGE_STATUS[c.status].tone}>{CHARGE_STATUS[c.status].label}</Pill>
                    {c.status === "partial" || (c.paid_cents > 0 && c.balance_cents > 0) ? <span className="muted">{usd(c.balance_cents)} left</span> : null}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
