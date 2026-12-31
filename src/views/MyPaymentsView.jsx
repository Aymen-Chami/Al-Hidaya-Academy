// A family's tuition: what's owed, what's been paid, and how to pay. The school records payments.
import { useState } from "react";
import { CreditCard, Download, Send } from "lucide-react";
import { tuitionApi } from "../api/endpoints";
import { ActionButton, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { CHARGE_STATUS, PAYMENT_METHODS, formatDay, parseUsd, plural, toDay, usd } from "../lib/domain";

export default function MyPaymentsView({ notify }) {
  const mine = useResource(tuitionApi.mine, { interval: 30000 });
  const { run, busy } = useAction(notify);
  if (mine.loading) return <LoadingState label="Loading your payments…" />;
  if (!mine.data) return <ErrorState error={mine.error} onRetry={mine.reload} />;
  const { charges, instructions, receipt_address: address } = mine.data;
  const years = [...new Set(charges.filter((c) => c.balance_cents <= 0).flatMap((c) => c.payments.map((p) => p.paid_on.slice(0, 4))))].sort().reverse();
  const owed = charges.reduce((sum, c) => sum + c.balance_cents, 0);

  return (
    <div className="page">
      <PageHeader eyebrow="Family" icon={CreditCard} title="Payments" description="The school records each payment after receiving it." />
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
                <Charge key={c.id} charge={c} run={run} busy={busy} reload={mine.reload} />
              ))}
            </ul>
          </section>
          {years.length > 0 && (
            <section className="panel section-gap" aria-labelledby="receipts-title">
              <h2 id="receipts-title" className="panel__title">
                Receipts
              </h2>
              <p className="muted">For your records or an expense claim. Each bill paid in full has its receipt above, or get a whole calendar year in one PDF.</p>
              <ReceiptAddress key={address} saved={address} busy={busy === "address"} onSave={(text) => run("address", () => tuitionApi.saveReceiptAddress(text), { success: text ? "Your address will be on your receipts." : "Address removed.", after: mine.reload })} />
              <div className="inline-form">
                {years.map((year) => (
                  <ActionButton key={year} className="btn btn--ghost" busy={busy === `year-${year}`} onClick={() => run(`year-${year}`, () => tuitionApi.receipt({ year }), { success: "The receipt was downloaded." })}>
                    <Download size={16} aria-hidden="true" />
                    {year}
                  </ActionButton>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}

function ReceiptAddress({ saved, busy, onSave }) {
  const [text, setText] = useState(saved);
  return (
    <form className="section-gap--sm" onSubmit={(e) => (e.preventDefault(), onSave(text.trim()))}>
      <Field label="Your home address" optional hint="Printed on your receipts only. Some companies ask for it.">
        <textarea className="input" rows={2} maxLength={300} autoComplete="street-address" value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <div className="inline-form">
        <ActionButton type="submit" className="btn btn--ghost btn--sm" busy={busy} disabled={text.trim() === saved}>
          Save address
        </ActionButton>
      </div>
    </form>
  );
}

function Charge({ charge: c, run, busy, reload }) {
  const [telling, setTelling] = useState(false);
  const key = `notice-${c.id}`;
  return (
    <li className="rows__item rows__item--wrap">
      <div className="rows__main">
        <p className="rows__title">{c.label}</p>
        <p className="muted">
          {c.child_names ?? plural(c.children, "child", "ren")} · due {formatDay(c.due_date)}
        </p>
        {c.discount_cents > 0 && <p className="muted">Your family discount saved you {usd(c.discount_cents)}.</p>}
        {c.payments.map((p) => (
          <p key={p.id} className="payment-line">
            Paid {usd(p.amount_cents)} by {PAYMENT_METHODS[p.method]} on {formatDay(p.paid_on)}
            {c.balance_cents <= 0 && (
              <button type="button" className="btn btn--link" onClick={() => run(`receipt-${p.id}`, () => tuitionApi.receipt({ payment_id: p.id }), { success: "The receipt was downloaded." })}>
                Receipt
              </button>
            )}
          </p>
        ))}
        {c.payments.length > 0 && c.balance_cents > 0 && <p className="muted">Your receipt will be ready once this is paid in full.</p>}
        {c.notice && (
          <p className="payment-line">
            <span>
              You told us you sent {usd(c.notice.amount_cents)} by {PAYMENT_METHODS[c.notice.method]} on {formatDay(c.notice.sent_on)}. The Principal will confirm it.
            </span>
            <button type="button" className="btn btn--link" disabled={busy === key} onClick={() => run(key, () => tuitionApi.withdrawPaid(c.id), { success: "Taken back.", after: reload })}>
              Undo
            </button>
          </p>
        )}
      </div>
      <div className="rows__end">
        <strong>{usd(c.amount_cents)}</strong>
        <Pill tone={CHARGE_STATUS[c.status].tone}>{CHARGE_STATUS[c.status].label}</Pill>
        {c.paid_cents > 0 && c.balance_cents > 0 && <span className="muted">{usd(c.balance_cents)} left</span>}
      </div>
      {c.balance_cents > 0 && !c.notice && (
        <div className="rows__tools">
          <button type="button" className="btn btn--ghost btn--sm" aria-expanded={telling} aria-label={`I sent a payment for ${c.label}`} onClick={() => setTelling((t) => !t)}>
            <Send size={15} aria-hidden="true" />I sent a payment
          </button>
        </div>
      )}
      {telling && !c.notice && (
        <NoticeForm
          charge={c}
          busy={busy === key}
          onSubmit={async (fields) => {
            const ok = await run(key, async () => (await tuitionApi.sayPaid(c.id, fields), true), { success: "Thank you. The Principal will confirm it.", after: reload });
            if (ok) setTelling(false);
          }}
        />
      )}
    </li>
  );
}

// This only tells the school; it doesn't move money.
function NoticeForm({ charge, busy, onSubmit }) {
  const [amount, setAmount] = useState((charge.balance_cents / 100).toFixed(2));
  const [method, setMethod] = useState("zelle");
  const [sentOn, setSentOn] = useState(() => toDay(new Date()));
  const [note, setNote] = useState("");
  const cents = parseUsd(amount);
  return (
    <form className="rows__form form-row" onSubmit={(e) => (e.preventDefault(), onSubmit({ amount_cents: cents, method, sent_on: sentOn, note: note.trim() || null }))}>
      <Field label="Amount you sent ($)">
        <input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={!cents} />
      </Field>
      <Field label="How">
        <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
          {Object.entries(PAYMENT_METHODS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Date">
        <input className="input" type="date" value={sentOn} max={toDay(new Date())} required onChange={(e) => setSentOn(e.target.value)} />
      </Field>
      <Field label="Note" optional>
        <input className="input" value={note} maxLength={200} placeholder="Check number, name on Zelle…" onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!cents}>
        Tell the school
      </ActionButton>
    </form>
  );
}
