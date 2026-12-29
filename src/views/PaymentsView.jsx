// Principal only: who paid and who hasn't (by month or quarter), recording payments, how each
// family pays, and the fees. The app keeps the records; it doesn't take payments itself.
import { useCallback, useState } from "react";
import { CreditCard, Download, Pencil, Plus, Settings2, Trash2, Users } from "lucide-react";
import { tuitionApi } from "../api/endpoints";
import { isPrincipal, useAuth } from "../auth/context";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill, SearchField, Segmented } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { CHARGE_STATUS, PAYMENT_METHODS, formatDay, fullName, parseUsd, plural, schoolYear, toDay, usd } from "../lib/domain";

const TABS = [
  { value: "report", label: "Who paid" },
  { value: "families", label: "Families" },
  { value: "fees", label: "Fees and reminders" },
];

export default function PaymentsView({ notify }) {
  const principal = isPrincipal(useAuth().user);
  const [tab, setTab] = useState("report");
  return (
    <div className="page">
      <PageHeader eyebrow="Tuition" icon={CreditCard} title="Payments" description="Record each payment you receive. Until you do, parents keep getting reminder emails." />
      <div className="page-tabs">
        <Segmented label="Section" options={principal ? TABS : TABS.filter((t) => t.value !== "fees")} value={tab} onChange={setTab} />
      </div>
      {tab === "report" && <Report notify={notify} onSetUp={principal ? () => setTab("fees") : null} />}
      {tab === "families" && <Families notify={notify} />}
      {tab === "fees" && <Fees notify={notify} onSaved={() => setTab("report")} />}
    </div>
  );
}

// ---------------------------------------------------------------- who paid

const isSettled = (c) => c.status === "paid" || c.status === "waived";

function Report({ notify, onSetUp }) {
  const [by, setBy] = useState("month");
  const [month, setMonth] = useState(() => toDay(new Date()).slice(0, 7));
  const [show, setShow] = useState("all");
  const [query, setQuery] = useState("");
  const day = `${month}-01`;
  const fetcher = useCallback(() => tuitionApi.report(by, day), [by, day]);
  const report = useResource(fetcher, { interval: 30000 });
  const { run, busy } = useAction(notify);
  const r = report.data;
  const q = query.trim().toLowerCase();
  const found = (r?.charges ?? []).filter((c) => !q || `${fullName(c.family)} ${c.family.email}`.toLowerCase().includes(q));
  const unpaid = found.filter((c) => !isSettled(c));
  const shown = show === "all" ? found : show === "unpaid" ? unpaid : found.filter(isSettled);

  if (r && !r.configured) {
    return (
      <EmptyState
        icon={Settings2}
        title={onSetUp ? "Set the fees first" : "The Principal hasn't set the fees yet"}
        action={
          onSetUp && (
            <button type="button" className="btn btn--primary" onClick={onSetUp}>
              Set the fees
            </button>
          )
        }
      >
        Once you save the monthly and quarterly fees, each family with an approved child is billed automatically.
      </EmptyState>
    );
  }
  return (
    <>
      <div className="attendance-toolbar">
        <Segmented
          label="Report by"
          value={by}
          onChange={setBy}
          options={[
            { value: "month", label: "Monthly" },
            { value: "quarter", label: "Quarterly" },
          ]}
        />
        <Field label={by === "month" ? "Month" : "Any month in the quarter"}>
          <input className="input" type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
        </Field>
        <SearchField id="family-search" query={query} setQuery={setQuery} label="Find a family" placeholder="Name or email" />
        <ActionButton className="btn btn--ghost" busy={busy === "pdf"} onClick={() => run("pdf", () => tuitionApi.reportPdf(by, day), { success: "The report was downloaded." })}>
          <Download size={16} aria-hidden="true" />
          PDF
        </ActionButton>
      </div>
      {report.loading ? (
        <LoadingState label="Loading payments…" />
      ) : !r ? (
        <ErrorState error={report.error} onRetry={report.reload} />
      ) : r.charges.length === 0 ? (
        <EmptyState icon={CreditCard} title={`Nothing billed for ${r.label}`}>
          Charges appear two weeks before they're due, for families with an approved child.
        </EmptyState>
      ) : (
        <>
          <div className="stat-row">
            {[
              ["Billed", r.billed_cents],
              ["Paid", r.paid_cents],
              ["Still owed", r.balance_cents],
            ].map(([label, cents]) => (
              <div key={label} className="stat">
                <span className="stat__value">{usd(cents)}</span>
                <span className="stat__label">
                  {label}, {r.label}
                </span>
              </div>
            ))}
          </div>
          <div className="page-tabs">
            <Segmented
              label="Show"
              value={show}
              onChange={setShow}
              options={[
                { value: "all", label: "Everyone", count: found.length },
                { value: "unpaid", label: "Not paid", count: unpaid.length },
                { value: "paid", label: "Paid", count: found.length - unpaid.length },
              ]}
            />
          </div>
          <section className="panel" aria-label="Families">
            {shown.length === 0 && <p className="muted">No families here.</p>}
            <ul className="rows">
              {shown.map((c) => (
                <Charge key={c.id} canChangeAmount={!!onSetUp} charge={c} notify={notify} reload={report.reload} />
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}

function Charge({ charge: c, canChangeAmount, notify, reload }) {
  const [open, setOpen] = useState(null); // "pay" | "amount" | a payment being removed
  const { run, busy } = useAction(notify);
  const close = () => {
    setOpen(null);
    reload();
  };
  return (
    <li className="rows__item rows__item--wrap">
      <div className="rows__main">
        <p className="rows__title">{fullName(c.family)}</p>
        <p className="muted">{[c.family.email, c.family.phone].filter(Boolean).join(" · ")}</p>
        <p className="muted">
          {c.label} · {plural(c.children, "child", "ren")} · due {formatDay(c.due_date)}
        </p>
        {c.payments.map((p) => (
          <p key={p.id} className="payment-line">
            {usd(p.amount_cents)} by {PAYMENT_METHODS[p.method]} on {formatDay(p.paid_on)}
            {p.note ? ` (${p.note})` : ""}
            <button type="button" className="icon-btn icon-btn--danger" onClick={() => setOpen(p)} aria-label={`Remove the ${usd(p.amount_cents)} payment`}>
              <Trash2 size={14} />
            </button>
          </p>
        ))}
      </div>
      <div className="rows__end">
        <strong>{usd(c.amount_cents)}</strong>
        <Pill tone={CHARGE_STATUS[c.status].tone}>{CHARGE_STATUS[c.status].label}</Pill>
        {c.paid_cents > 0 && c.balance_cents > 0 && <span className="muted">{usd(c.balance_cents)} left</span>}
      </div>
      <div className="rows__tools">
        {c.balance_cents > 0 && (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => setOpen(open === "pay" ? null : "pay")} aria-expanded={open === "pay"}>
            <Plus size={15} aria-hidden="true" />
            Record payment
          </button>
        )}
        {canChangeAmount && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(open === "amount" ? null : "amount")} aria-expanded={open === "amount"}>
            <Pencil size={15} aria-hidden="true" />
            Change amount
          </button>
        )}
      </div>
      {open === "pay" && <PaymentForm charge={c} busy={busy === "pay"} onSubmit={(fields) => run("pay", () => tuitionApi.pay(c.id, fields), { success: "Payment recorded." }).then((ok) => ok && close())} />}
      {open === "amount" && (
        <AmountForm charge={c} busy={busy === "amount"} onSubmit={(cents) => run("amount", async () => (await tuitionApi.setAmount(c.id, cents), true), { success: "Amount changed." }).then((ok) => ok && close())} />
      )}
      {open?.id && (
        <div className="rows__form">
          <ConfirmStrip
            title={`Remove the ${usd(open.amount_cents)} payment?`}
            body="Do this only if it was entered by mistake. The family will show as owing it again."
            confirmLabel="Remove payment"
            busy={busy === "remove"}
            onCancel={() => setOpen(null)}
            onConfirm={() => run("remove", () => tuitionApi.removePayment(open.id), { success: "Payment removed.", after: close })}
          />
        </div>
      )}
    </li>
  );
}

function PaymentForm({ charge, busy, onSubmit }) {
  const [amount, setAmount] = useState((charge.balance_cents / 100).toFixed(2));
  const [method, setMethod] = useState("cash");
  const [paidOn, setPaidOn] = useState(() => toDay(new Date()));
  const [note, setNote] = useState("");
  const cents = parseUsd(amount);
  return (
    <form
      className="rows__form form-row"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({ amount_cents: cents, method, paid_on: paidOn, note: note.trim() || null });
      }}
    >
      <Field label="Amount ($)">
        <input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={!cents} />
      </Field>
      <Field label="Paid by">
        <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
          {Object.entries(PAYMENT_METHODS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Date">
        <input className="input" type="date" value={paidOn} max={toDay(new Date())} required onChange={(e) => setPaidOn(e.target.value)} />
      </Field>
      <Field label="Note" optional>
        <input className="input" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="Check number…" />
      </Field>
      <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={!cents}>
        Save payment
      </ActionButton>
    </form>
  );
}

function AmountForm({ charge, busy, onSubmit }) {
  const [amount, setAmount] = useState((charge.amount_cents / 100).toFixed(2));
  const cents = parseUsd(amount);
  return (
    <form className="rows__form form-row" onSubmit={(e) => (e.preventDefault(), onSubmit(cents))}>
      <Field label={`Amount for ${charge.label} ($)`} hint="Enter 0 to waive it.">
        <input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={cents === null} />
      </Field>
      <ActionButton type="submit" className="btn btn--primary" busy={busy} disabled={cents === null}>
        Save amount
      </ActionButton>
    </form>
  );
}

// ---------------------------------------------------------------- families

function Families({ notify }) {
  const families = useResource(tuitionApi.families, { interval: 0 });
  const { run, busy } = useAction(notify);
  if (families.loading) return <LoadingState label="Loading families…" />;
  if (!families.data) return <ErrorState error={families.error} onRetry={families.reload} />;
  const { families: list, children_without_family: unlinked } = families.data;
  return (
    <section className="panel" aria-labelledby="plans-title">
      <h2 id="plans-title" className="panel__title">
        How each family pays
      </h2>
      <p className="panel__subtitle">Everyone starts on monthly. If a family has already paid part of a quarter, a change starts with the next quarter.</p>
      {unlinked > 0 && (
        <p className="notice">
          {plural(unlinked, "approved child", "ren")} {unlinked === 1 ? "has" : "have"} no family account, so tuition can't be tracked for them. Link them to an account on the Classes or People page.
        </p>
      )}
      {list.length === 0 && (
        <EmptyState size="compact" icon={Users} title="No families yet">
          Families appear once a child is approved for a class.
        </EmptyState>
      )}
      <ul className="rows">
        {list.map((f) => (
          <li key={f.id} className="rows__item">
            <div className="rows__main">
              <p className="rows__title">{fullName(f)}</p>
              <p className="muted">
                {f.email} · {plural(f.children, "child", "ren")}
              </p>
            </div>
            <select
              className="input input--sm level-select"
              aria-label={`Plan for ${fullName(f)}`}
              value={f.plan}
              disabled={busy === `plan-${f.id}`}
              onChange={(e) => run(`plan-${f.id}`, () => tuitionApi.setPlan(f.id, e.target.value), { success: "Plan saved.", after: families.reload })}
            >
              <option value="monthly">Monthly</option>
              <option value="quarterly">Quarterly</option>
            </select>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- fees

function Fees({ notify, onSaved }) {
  const settings = useResource(tuitionApi.settings, { interval: 0 });
  if (settings.loading) return <LoadingState label="Loading fees…" />;
  if (settings.error) return <ErrorState error={settings.error} onRetry={settings.reload} />;
  return <FeesForm saved={settings.data} notify={notify} onSaved={onSaved} />;
}

function FeesForm({ saved, notify, onSaved }) {
  const { run, busy } = useAction(notify);
  const [f, setF] = useState(() => {
    const today = toDay(new Date());
    return {
      monthly: saved ? (saved.monthly_cents / 100).toFixed(2) : "",
      quarterly: saved ? (saved.quarterly_cents / 100).toFixed(2) : "",
      discount: String(saved?.sibling_discount_percent ?? 0),
      dueDay: String(saved?.due_day ?? 1),
      first: (saved?.first_month ?? today).slice(0, 7),
      last: (saved?.last_month ?? `${schoolYear(today).to.slice(0, 4)}-06-01`).slice(0, 7),
      before: String(saved?.remind_days_before ?? 3),
      on: saved?.reminders_on ?? true,
      instructions: saved?.instructions ?? "",
    };
  });
  const bind = (key) => ({ value: f[key], onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  const monthly = parseUsd(f.monthly);
  const quarterly = parseUsd(f.quarterly);

  const submit = async (e) => {
    e.preventDefault();
    const fields = {
      monthly_cents: monthly,
      quarterly_cents: quarterly,
      sibling_discount_percent: Number(f.discount),
      due_day: Number(f.dueDay),
      first_month: `${f.first}-01`,
      last_month: `${f.last}-01`,
      remind_days_before: Number(f.before),
      reminders_on: f.on,
      instructions: f.instructions,
    };
    if (await run("save", async () => (await tuitionApi.saveSettings(fields), true), { success: "Fees saved." })) onSaved();
  };

  return (
    <form className="panel" onSubmit={submit}>
      <h2 className="panel__title">Fees</h2>
      <p className="panel__subtitle">Changes apply to current and future charges that nobody has paid toward yet.</p>
      <div className="form-row section-gap--sm">
        <Field label="Monthly fee ($)" hint="For the first child.">
          <input className="input" inputMode="decimal" required placeholder="50.00" {...bind("monthly")} />
        </Field>
        <Field label="Quarterly fee ($)" hint="For the first child.">
          <input className="input" inputMode="decimal" required placeholder="140.00" {...bind("quarterly")} />
        </Field>
        <Field label="Sibling discount (%)" hint="For each other child.">
          <input className="input" type="number" min="0" max="100" required {...bind("discount")} />
        </Field>
        <Field label="Due on day" hint="Day of the month, 1 to 28.">
          <input className="input" type="number" min="1" max="28" required {...bind("dueDay")} />
        </Field>
        <Field label="First month billed">
          <input className="input" type="month" required {...bind("first")} />
        </Field>
        <Field label="Last month billed">
          <input className="input" type="month" required min={f.first} {...bind("last")} />
        </Field>
      </div>
      <Field label="How to pay" optional hint="Parents see this on their Payments page and in reminders.">
        <textarea className="input" rows={3} maxLength={1000} placeholder="Zelle to…, PayPal to…, checks payable to…" {...bind("instructions")} />
      </Field>
      <h2 className="panel__title section-gap--sm">Reminders</h2>
      <p className="panel__subtitle">Parents who haven't paid get an email before the due date, on it, and then every 2 days until you record the payment.</p>
      <div className="form-row section-gap--sm">
        <label className="check">
          <input type="checkbox" checked={f.on} onChange={(e) => setF((x) => ({ ...x, on: e.target.checked }))} />
          Send reminders
        </label>
        <Field label="Days before the due date">
          <input className="input" type="number" min="1" max="14" required disabled={!f.on} {...bind("before")} />
        </Field>
      </div>
      <div className="panel__footer">
        <ActionButton type="submit" className="btn btn--primary" busy={busy === "save"} disabled={monthly === null || quarterly === null}>
          Save
        </ActionButton>
      </div>
    </form>
  );
}
