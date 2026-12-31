// Principal only: who paid and who hasn't (by month or quarter), recording payments, how each
// family pays, and the fees. The app keeps the records; it doesn't take payments itself.
import { useCallback, useState } from "react";
import { CreditCard, Download, Pencil, Plus, Settings2, Trash2, Users } from "lucide-react";
import { tuitionApi } from "../api/endpoints";
import DataTable from "../components/DataTable";
import PaymentUpload from "../components/PaymentUpload";
import { ActionButton, ConfirmStrip, EmptyState, ErrorState, Field, LoadingState, PageHeader, Pill, SearchField, Segmented } from "../components/ui";
import { useAction, useResource } from "../lib/hooks";
import { CHARGE_STATUS, PAYMENT_METHODS, formatDay, fullName, listName, parseUsd, plural, schoolQuarters, schoolYear, toDay, usd } from "../lib/domain";

const TABS = [
  { value: "report", label: "Who paid" },
  { value: "families", label: "Families" },
  { value: "upload", label: "Upload" },
  { value: "fees", label: "Fees and reminders" },
];

export default function PaymentsView({ notify }) {
  const [tab, setTab] = useState("report");
  return (
    <div className="page">
      <PageHeader eyebrow="Tuition" icon={CreditCard} title="Payments" description="Record each payment you receive. Until you do, parents keep getting reminder emails." />
      <div className="page-tabs">
        <Segmented label="Section" options={TABS} value={tab} onChange={setTab} />
      </div>
      {tab === "report" && <Report notify={notify} onSetUp={() => setTab("fees")} />}
      {tab === "families" && <Families notify={notify} />}
      {tab === "upload" && <PaymentUpload notify={notify} onDone={() => setTab("report")} />}
      {tab === "fees" && <Fees notify={notify} onSaved={() => setTab("report")} />}
    </div>
  );
}

// ---------------------------------------------------------------- who paid

// Whether a family is what was typed: either parent's name, the email, or a child.
const matches = (q, family, children) => !q || [fullName(family), listName(family), family.email, family.father, family.mother, children].some((text) => text?.toLowerCase().includes(q));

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
  const found = (r?.charges ?? []).filter((c) => matches(q, c.family, c.child_names));
  const reported = found.filter((c) => c.notice);
  const unpaid = found.filter((c) => !isSettled(c));
  const shown = show === "all" ? found : show === "said" ? reported : show === "unpaid" ? unpaid : found.filter(isSettled);

  if (r && !r.configured) {
    return (
      <EmptyState
        icon={Settings2}
        title="Set the fees first"
        action={
          <button type="button" className="btn btn--primary" onClick={onSetUp}>
            Set the fees
          </button>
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
        <SearchField id="family-search" query={query} setQuery={setQuery} label="Find a family" placeholder="Parent, child or email" />
        <ActionButton className="btn btn--ghost" busy={busy === "pdf"} onClick={() => run("pdf", () => tuitionApi.reportPdf(by, day), { success: "The report was downloaded." })}>
          <Download size={16} aria-hidden="true" />
          PDF
        </ActionButton>
      </div>
      {report.loading ? (
        <LoadingState label="Loading payments…" />
      ) : !r ? (
        <ErrorState error={report.error} onRetry={report.reload} />
      ) : r.charges.length === 0 && r.reported_elsewhere.length === 0 ? (
        <EmptyState icon={CreditCard} title={`Nothing billed for ${r.label}`}>
          Charges appear two weeks before they're due, for families with an approved child.
        </EmptyState>
      ) : (
        <>
          {r.reported_elsewhere.length > 0 && (
            <section className="section-gap" aria-labelledby="elsewhere-title">
              <h2 id="elsewhere-title" className="attendance-group__title">
                Parents say they paid, for other months
              </h2>
              <Charges label="Reported payments for other months" charges={r.reported_elsewhere} notify={notify} reload={report.reload} />
            </section>
          )}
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
                { value: "said", label: "Say they paid", count: reported.length },
                { value: "unpaid", label: "Not paid", count: unpaid.length },
                { value: "paid", label: "Paid", count: found.length - unpaid.length },
              ]}
            />
          </div>
          {shown.length === 0 ? <p className="muted">No families here.</p> : <Charges label={`Payments for ${r.label}`} charges={shown} notify={notify} reload={report.reload} />}
        </>
      )}
    </>
  );
}

// One line per bill, by family name, with those a parent says they paid on top. Recording a payment or changing the amount opens under the line.
function Charges({ label, charges, notify, reload }) {
  const [open, setOpen] = useState(null); // { id, what: "pay" | "amount" | a payment being removed }
  const { run, busy } = useAction(notify);
  const close = () => {
    setOpen(null);
    reload();
  };
  const toggle = (c, what) => setOpen(open?.id === c.id && open.what === what ? null : { id: c.id, what });
  const isOpen = (c, what) => open?.id === c.id && open.what === what;

  const columns = [
    {
      key: "family",
      label: "Family",
      brief: true,
      value: (c) => `${c.family.last_name} ${c.family.first_name}`,
      render: (c) => (
        <>
          <strong>{listName(c.family)}</strong>
          <span className="table__sub">{[c.family.email, c.family.phone].filter(Boolean).join(" · ")}</span>
          {(c.family.father || c.family.mother) && <span className="table__sub">Parents: {[c.family.father, c.family.mother].filter(Boolean).join(" and ")}</span>}
        </>
      ),
    },
    {
      key: "for",
      label: "For",
      render: (c) => (
        <>
          {c.label}
          <span className="table__sub">{c.child_names ?? plural(c.children, "child", "ren")}</span>
        </>
      ),
    },
    { key: "due", label: "Due", value: (c) => c.due_date, render: (c) => formatDay(c.due_date) },
    { key: "amount", label: "Amount", value: (c) => c.amount_cents, render: (c) => usd(c.amount_cents) },
    {
      key: "paid",
      label: "Paid",
      value: (c) => c.paid_cents,
      render: (c) =>
        c.payments.length > 0 &&
        c.payments.map((p) => (
            <span key={p.id} className="payment-line">
              <span>
                {usd(p.amount_cents)}
                <span className="table__sub">
                  {PAYMENT_METHODS[p.method]}, {formatDay(p.paid_on)}
                  {p.note ? ` (${p.note})` : ""}
                </span>
              </span>
              <button type="button" className="icon-btn icon-btn--danger" onClick={() => setOpen({ id: c.id, what: p })} aria-label={`Remove the ${usd(p.amount_cents)} payment`}>
                <Trash2 size={14} />
              </button>
            </span>
          )),
    },
    { key: "left", label: "Still owed", brief: true, value: (c) => c.balance_cents, render: (c) => c.balance_cents > 0 && <strong>{usd(c.balance_cents)}</strong> },
    {
      key: "status",
      label: "Status",
      brief: true,
      value: (c) => ["overdue", "due", "partial", "paid", "waived"].indexOf(c.status),
      render: (c) => (c.notice ? <Pill tone="info">Check: sent?</Pill> : <Pill tone={CHARGE_STATUS[c.status].tone}>{CHARGE_STATUS[c.status].label}</Pill>),
    },
    {
      key: "actions",
      label: "",
      end: true,
      render: (c) => (
        <span className="table__actions">
          {c.balance_cents > 0 && (
            <button type="button" className="btn btn--primary btn--sm" onClick={() => toggle(c, "pay")} aria-expanded={isOpen(c, "pay")} aria-label={`Record payment from ${fullName(c.family)}`}>
              <Plus size={15} aria-hidden="true" />
              Record payment
            </button>
          )}
          <button type="button" className="icon-btn" onClick={() => toggle(c, "amount")} aria-expanded={isOpen(c, "amount")} aria-label={`Change amount for ${fullName(c.family)}`} title="Change amount">
            <Pencil size={15} aria-hidden="true" />
          </button>
        </span>
      ),
    },
  ];

  const detail = (c) => {
    if (c.notice && open?.id !== c.id) return <Notice charge={c} busy={busy} run={run} reload={reload} />;
    if (open?.id !== c.id) return null;
    if (open.what === "pay") return <PaymentForm charge={c} busy={busy === "pay"} onSubmit={(fields) => run("pay", () => tuitionApi.pay(c.id, fields), { success: "Payment recorded." }).then((ok) => ok && close())} />;
    if (open.what === "amount")
      return (
        <AmountForm charge={c} busy={busy === "amount"} onSubmit={(cents) => run("amount", async () => (await tuitionApi.setAmount(c.id, cents), true), { success: "Amount changed." }).then((ok) => ok && close())} />
      );
    return (
      <ConfirmStrip
        title={`Remove the ${usd(open.what.amount_cents)} payment?`}
        body="Do this only if it was entered by mistake. The family will show as owing it again."
        confirmLabel="Remove payment"
        busy={busy === "remove"}
        onCancel={() => setOpen(null)}
        onConfirm={() => run("remove", () => tuitionApi.removePayment(open.what.id), { success: "Payment removed.", after: close })}
      />
    );
  };

  return <DataTable label={label} columns={columns} rows={charges} rowLabel={(c) => fullName(c.family)} initialSort="family" pinned={(c) => c.notice} renderDetail={detail} />;
}

// A parent says they sent this. Confirming records it as a payment.
function Notice({ charge: c, busy, run, reload }) {
  const n = c.notice;
  return (
    <div className="notice notice--payment">
      <span>
        {c.family.first_name} says they sent <strong>{usd(n.amount_cents)}</strong> by {PAYMENT_METHODS[n.method]} on {formatDay(n.sent_on)}
        {n.note && ` (${n.note})`}. Has it arrived?
      </span>
      <span className="rows__tools">
        <ActionButton className="btn btn--primary btn--sm" busy={busy === `yes-${n.id}`} onClick={() => run(`yes-${n.id}`, () => tuitionApi.confirmNotice(n.id), { success: "Payment recorded.", after: reload })}>
          Yes, record it
        </ActionButton>
        <ActionButton className="btn btn--ghost btn--sm" busy={busy === `no-${n.id}`} onClick={() => run(`no-${n.id}`, () => tuitionApi.rejectNotice(n.id), { success: "We told them it hasn't arrived.", after: reload })}>
          Not received
        </ActionButton>
      </span>
    </div>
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
  const [query, setQuery] = useState("");
  const families = useResource(tuitionApi.families, { interval: 0 });
  const { run, busy } = useAction(notify);
  if (families.loading) return <LoadingState label="Loading families…" />;
  if (!families.data) return <ErrorState error={families.error} onRetry={families.reload} />;
  const { families: list, children_without_family: unlinked } = families.data;
  const q = query.trim().toLowerCase();
  const shown = list.filter((f) => matches(q, f, f.children.map(fullName).join(", ")));
  return (
    <section className="panel" aria-labelledby="plans-title">
      <h2 id="plans-title" className="panel__title">
        How each child is paid for
      </h2>
      <p className="panel__subtitle">Everyone starts on monthly. A family with children on both plans gets a bill for each. If a bill has already been paid toward, a change starts with the next quarter.</p>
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
      {list.length > 0 && (
        <div className="section-gap--sm">
          <SearchField id="plan-search" query={query} setQuery={setQuery} label="Find a family" placeholder="Parent, child or email" />
        </div>
      )}
      {list.length > 0 && shown.length === 0 && <p className="muted">No families match.</p>}
      <ul className="rows">
        {shown.map((f) => (
          <li key={f.id} className="rows__item family-plans">
            <div className="rows__main">
              <strong>{listName(f)}</strong>
              <span className="table__sub">{f.email}</span>
              {(f.father || f.mother) && <span className="table__sub">Parents: {[f.father, f.mother].filter(Boolean).join(" and ")}</span>}
            </div>
            <ul className="child-plans">
              {f.children.map((k) => (
                <li key={k.id}>
                  <span>
                    {fullName(k)}
                    {k.plan_starts && <span className="table__sub">Starts {formatDay(k.plan_starts)}. The current bill is already paid toward, or you changed it.</span>}
                  </span>
                  <select
                    className="input input--sm"
                    aria-label={`Plan for ${fullName(k)}`}
                    value={k.plan}
                    disabled={busy === `plan-${k.id}`}
                    onChange={(e) => run(`plan-${k.id}`, () => tuitionApi.setPlan(k.id, e.target.value), { success: "Plan saved.", after: families.reload })}
                  >
                    <option value="monthly">Monthly</option>
                    <option value="quarterly">Quarterly</option>
                  </select>
                </li>
              ))}
            </ul>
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
      freeFrom: String(saved?.free_from_child ?? ""),
      dueDay: String(saved?.due_day ?? 1),
      first: (saved?.first_month ?? today).slice(0, 7),
      last: (saved?.last_month ?? `${schoolYear(today).to.slice(0, 4)}-06-01`).slice(0, 7),
      before: String(saved?.remind_days_before ?? 3),
      beforeQuarterly: String(saved?.remind_days_before_quarterly ?? 14),
      on: saved?.reminders_on ?? true,
      instructions: saved?.instructions ?? "",
    };
  });
  const bind = (key) => ({ value: f[key], onChange: (e) => setF((x) => ({ ...x, [key]: e.target.value })) });
  const monthly = parseUsd(f.monthly);
  const quarterly = parseUsd(f.quarterly);

  const [effect, setEffect] = useState(null); // what saving would do, while waiting for a yes
  const save = async (fields) => {
    if (await run("save", async () => (await tuitionApi.saveSettings(fields), true), { success: "Fees saved." })) onSaved();
  };
  const submit = async (e) => {
    e.preventDefault();
    const fields = {
      monthly_cents: monthly,
      quarterly_cents: quarterly,
      sibling_discount_percent: Number(f.discount),
      free_from_child: f.freeFrom ? Number(f.freeFrom) : null,
      due_day: Number(f.dueDay),
      first_month: `${f.first}-01`,
      last_month: `${f.last}-01`,
      remind_days_before: Number(f.before),
      remind_days_before_quarterly: Number(f.beforeQuarterly),
      reminders_on: f.on,
      instructions: f.instructions,
    };
    const change = await run("save", () => tuitionApi.previewSettings(fields));
    if (!change) return;
    if (change.added + change.changed + change.removed > 0) setEffect({ ...change, fields });
    else await save(fields);
  };

  return (
    <form className="panel" onSubmit={submit} onChange={() => setEffect(null)}>
      <h2 className="panel__title">Fees</h2>
      <p className="panel__subtitle">Changes apply to current and future charges that nobody has paid toward yet. A new due day or month applies to bills that aren't due yet.</p>
      {saved && f.last < toDay(new Date()).slice(0, 7) && (
        <p className="notice" role="status">
          The last month billed has passed, so families get no new bills. Set the months for the new school year.
        </p>
      )}
      <div className="form-row section-gap--sm">
        <Field label="Monthly fee ($)" hint="For the first child.">
          <input className="input" inputMode="decimal" required placeholder="50.00" {...bind("monthly")} />
        </Field>
        <Field label="Quarterly fee ($)" hint="For the first child.">
          <input className="input" inputMode="decimal" required placeholder="140.00" {...bind("quarterly")} />
        </Field>
        <Field label="Sibling discount (%)" hint="For each child after the first.">
          <input className="input" type="number" min="0" max="100" required {...bind("discount")} />
        </Field>
        <Field label="Children are free from child number" optional hint="4 means the fourth child and any after. Empty means nobody is free.">
          <input className="input" type="number" min="2" max="20" {...bind("freeFrom")} />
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
      {monthly !== null && quarterly !== null && <FeeExample monthly={monthly} quarterly={quarterly} discount={Number(f.discount)} freeFrom={Number(f.freeFrom) || Infinity} />}
      <Field label="How to pay" optional hint="Parents see this on their Payments page and in reminders.">
        <textarea className="input" rows={3} maxLength={1000} placeholder="Zelle to…, PayPal to…, checks payable to…" {...bind("instructions")} />
      </Field>
      <h2 className="panel__title section-gap--sm">Reminders</h2>
      <p className="panel__subtitle">
        Parents who haven't paid get an email before the due date, on it, and then every 2 days until you record the payment. Choose who pays monthly or quarterly under Families.
      </p>
      <div className="section-gap--sm">
        <label className="check">
          <input type="checkbox" checked={f.on} onChange={(e) => setF((x) => ({ ...x, on: e.target.checked }))} />
          Send reminders
        </label>
      </div>
      <div className="reminder-plans">
        <ReminderPlan title="Monthly bills" dues={dueDates(f, "monthly")} before={f.before} on={f.on} bind={bind("before")} />
        <ReminderPlan title="Quarterly bills" dues={dueDates(f, "quarterly")} before={f.beforeQuarterly} on={f.on} bind={bind("beforeQuarterly")} />
      </div>
      {effect ? (
        <ConfirmStrip
          title="Save these fees?"
          tone="info"
          icon={CreditCard}
          body={`${effectText(effect)} All bills together go from ${usd(effect.before_cents)} to ${usd(effect.after_cents)}. Bills that were paid toward, reported as paid, or changed by you stay as they are.`}
          confirmLabel="Save"
          busy={busy === "save"}
          onCancel={() => setEffect(null)}
          onConfirm={() => save(effect.fields)}
        />
      ) : (
        <div className="panel__footer">
          <ActionButton type="submit" className="btn btn--primary" busy={busy === "save"} disabled={monthly === null || quarterly === null}>
            Save
          </ActionButton>
        </div>
      )}
    </form>
  );
}

function effectText({ added, changed, removed }) {
  const parts = [added && `${plural(added, "bill")} will be made`, changed && `${plural(changed, "bill")} will change`, removed && `${plural(removed, "bill")} will be removed`].filter(Boolean);
  return `${parts.join(", ")}.`;
}

// What a family pays altogether, worked out like the server does, so the settings can be checked.
function FeeExample({ monthly, quarterly, discount, freeFrom }) {
  const total = (children, fee) => {
    const sibling = Math.round((fee * (100 - discount)) / 100);
    return Array.from({ length: children }, (_, i) => (i + 1 >= freeFrom ? 0 : i === 0 ? fee : sibling)).reduce((a, b) => a + b, 0);
  };
  return (
    <div className="fee-example">
      <table className="reminder-dates" aria-label="What a family pays">
        <thead>
          <tr>
            <th scope="col">A family with</th>
            <th scope="col">Monthly</th>
            <th scope="col">Quarterly</th>
          </tr>
        </thead>
        <tbody>
          {[1, 2, 3, 4].map((n) => (
            <tr key={n}>
              <th scope="row">{plural(n, "child", "ren")}</th>
              <td>{usd(total(n, monthly))}</td>
              <td>{usd(total(n, quarterly))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// When bills are due between the first and last month billed, like the server works them out: every
// month, or the first billed month of each quarter.
function dueDates(f, plan) {
  if (!f.first || !f.last || !(f.dueDay >= 1 && f.dueDay <= 28)) return [];
  const months = [];
  for (let [y, m] = f.first.split("-").map(Number); months.length < 24; m === 12 ? ((y += 1), (m = 1)) : (m += 1)) {
    const month = `${y}-${String(m).padStart(2, "0")}`;
    if (month > f.last) break;
    months.push(`${month}-${String(f.dueDay).padStart(2, "0")}`);
  }
  if (plan === "monthly") return months;
  const quarterOf = (day) => schoolQuarters(day).find((q) => day >= q.from && day <= q.to).from;
  return months.filter((day, i) => i === 0 || quarterOf(day) !== quarterOf(months[i - 1]));
}

// One plan's setting, with the dates it leads to.
function ReminderPlan({ title, dues, before, on, bind }) {
  const today = toDay(new Date());
  const days = Number(before);
  const valid = days >= 1 && days <= 14;
  const next = dues.filter((d) => d >= today).slice(0, 3);
  const short = (d) => formatDay(d, { month: "short", day: "numeric" });
  const firstEmail = (due) => {
    const [y, m, d] = due.split("-").map(Number);
    return toDay(new Date(y, m - 1, d - days));
  };
  return (
    <fieldset className="reminder-plan">
      <legend className="rows__title">{title}</legend>
      <Field label="First reminder, days before it's due">
        <input className="input" type="number" min="1" max="14" required disabled={!on} {...bind} />
      </Field>
      {!on ? (
        <p className="muted">Reminders are off.</p>
      ) : next.length === 0 || !valid ? (
        <p className="muted">{valid ? "No more bills between these months." : "Enter 1 to 14 days."}</p>
      ) : (
        <table className="reminder-dates" aria-label={`Next dates for ${title.toLowerCase()}`}>
          <thead>
            <tr>
              <th scope="col">Due</th>
              <th scope="col">First reminder</th>
            </tr>
          </thead>
          <tbody>
            {next.map((due) => (
              <tr key={due}>
                <th scope="row">{short(due)}</th>
                <td>{firstEmail(due) < today ? "Right away, if unpaid" : short(firstEmail(due))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </fieldset>
  );
}
