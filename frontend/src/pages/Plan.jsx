import { useState } from 'react';
import Icon from '../components/Icon';
import { useApp } from '../lib/appContext';
import { formatDate, formatLimit, formatMoney, formatMoneyWhole, paymentMethodLabel, periodLabel } from '../lib/format';
import { payWithRazorpay } from '../lib/razorpay';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

/** The owner's plan: what they're on, what they use, choosing and paying for a plan, and past payments. */
export default function Plan() {
  const { setSubscription } = useApp();
  const { data, error, loading, setData } = useApi(() => api.subscription(), []);
  const [period, setPeriod] = useState(null);
  const [paying, setPaying] = useState(null); // plan id
  const [message, setMessage] = useState(null);

  if (loading && !data) return <p className="admin-empty" role="status">Loading…</p>;
  if (error && !data) return <p className="form-message is-error" role="alert">{error.message}</p>;
  const chosenPeriod = period || data.billing_period;

  async function pay(plan) {
    setMessage(null);
    setPaying(plan.id);
    try {
      const order = await api.checkout(plan.id, chosenPeriod);
      const response = await payWithRazorpay(order);
      if (!response) {
        setMessage({ tone: 'warning', text: 'The payment window was closed. Nothing was charged unless you finished paying; if you did, it will show here within a few minutes.' });
        return;
      }
      const updated = await api.confirmPayment(response);
      setData(updated);
      setSubscription(updated);
      setMessage({ tone: 'success', text: `Thank you! You're on ${updated.plan.name} until ${formatDate(updated.ends_at)}.` });
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    } finally {
      setPaying(null);
    }
  }

  return (
    <>
      <div className="page-heading"><h1>Plan & billing</h1><p>Your QuickNote plan, what it includes, and payments. Prices include GST.</p></div>
      <div className="admin-stack">
        <CurrentPlan subscription={data} />
        {message && <p className={`form-message is-${message.tone}`} role="status">{message.text}</p>}
        <section className="admin-card">
          <div className="admin-card-heading">
            <div><h2>Choose a plan</h2><p>Paying for the plan you're on adds to the end of it. Switching plans starts the new one today, and unused days are carried over.</p></div>
            <div className="segmented" role="group" aria-label="Billing period">
              {['monthly', 'yearly'].map((id) => (
                <button key={id} type="button" aria-pressed={chosenPeriod === id} onClick={() => setPeriod(id)}>{id === 'monthly' ? 'Monthly' : 'Yearly'}</button>
              ))}
            </div>
          </div>
          {!data.online_payments && (
            <div className="admin-alert" role="status"><Icon name="alert" size={18} /><span>Online payment isn't available yet. To change or pay for your plan, please contact QuickNote support.</span></div>
          )}
          <div className="plan-grid">
            {data.plans.map((plan) => (
              <PlanCard key={plan.id} plan={plan} period={chosenPeriod} subscription={data} busy={paying === plan.id}
                disabled={!data.online_payments || paying !== null} onPay={() => pay(plan)} />
            ))}
          </div>
        </section>
        <Payments payments={data.payments} />
      </div>
    </>
  );
}

function CurrentPlan({ subscription: s }) {
  const { plan, usage } = s;
  let status;
  if (s.state === 'trial') status = `Free trial: ${s.days_left} ${s.days_left === 1 ? 'day' : 'days'} left, until ${formatDate(s.ends_at)}.`;
  else if (s.state === 'paid') status = `Paid until ${formatDate(s.ends_at)}.`;
  else if (s.state === 'grace') status = `Your paid period has ended. Pay by ${formatDate(s.ends_at)} to keep ${plan.name}; after that the store moves to Free.`;
  else status = 'Free forever, with the limits below. Billing never stops, whatever the plan.';
  return (
    <section className={`admin-card current-plan${s.state === 'grace' ? ' is-due' : ''}`}>
      <div className="admin-card-heading">
        <div><h2>You're on {plan.name}</h2><p>{status}</p></div>
      </div>
      <div className="usage-grid">
        <UsageMeter label="Staff accounts" used={usage.users} limit={plan.max_users} />
        <UsageMeter label="Products on sale" used={usage.products} limit={plan.max_products} />
        <p className="usage-item"><span>Voice entry</span><strong>{plan.voice_entry ? 'Included' : 'Not included'}</strong></p>
      </div>
    </section>
  );
}

function UsageMeter({ label, used, limit }) {
  const full = limit != null && used >= limit;
  return (
    <div className="usage-item">
      <span>{label}</span>
      <strong className={full ? 'is-full' : ''}>{used} of {formatLimit(limit)}</strong>
      {limit != null && <meter min={0} max={limit} value={Math.min(used, limit)} high={limit * 0.9} optimum={0}>{used} of {limit}</meter>}
    </div>
  );
}

function PlanCard({ plan, period, subscription, busy, disabled, onPay }) {
  const amount = period === 'yearly' ? plan.yearly_price : plan.monthly_price;
  const isCurrent = subscription.plan.id === plan.id;
  const saving = plan.monthly_price * 12 - plan.yearly_price;
  const free = plan.monthly_price === 0 && plan.yearly_price === 0;
  const renew = isCurrent && ['paid', 'grace'].includes(subscription.state);
  return (
    <article className={`plan-card${isCurrent ? ' is-current' : ''}`}>
      <div>
        <h3>{plan.name} {isCurrent && <span className="badge is-success">Your plan</span>}</h3>
        <p className="plan-price">{free ? 'Free' : <>{formatMoneyWhole(amount)}<small> / {periodLabel[period]}</small></>}</p>
        {period === 'yearly' && saving > 0 && <p className="line-meta">Save {formatMoneyWhole(saving)} a year</p>}
        {plan.description && <p className="hint">{plan.description}</p>}
      </div>
      <ul className="plan-features">
        <li><Icon name="check" size={15} /> {plan.max_users == null ? 'Any number of staff' : `${plan.max_users} staff ${plan.max_users === 1 ? 'account' : 'accounts'}`}</li>
        <li><Icon name="check" size={15} /> {plan.max_products == null ? 'Any number of products' : `Up to ${formatLimit(plan.max_products)} products`}</li>
        <li className={plan.voice_entry ? '' : 'is-missing'}><Icon name={plan.voice_entry ? 'check' : 'close'} size={15} /> Voice entry</li>
        <li><Icon name="check" size={15} /> Billing, GST, stock and reports</li>
      </ul>
      {free ? <p className="hint">Stores move here when a trial or paid plan ends.</p> : (
        <button type="button" className={isCurrent ? 'secondary-button' : 'primary-button'} disabled={disabled} onClick={onPay}>
          {busy ? 'Opening payment…' : `${renew ? 'Renew' : 'Pay'} ${formatMoneyWhole(amount)}`}
        </button>
      )}
    </article>
  );
}

function Payments({ payments }) {
  return (
    <section className="admin-card">
      <div className="admin-card-heading"><div><h2>Payments</h2></div></div>
      {payments.length ? (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th scope="col">Paid on</th><th scope="col">Plan</th><th scope="col">Covers</th><th scope="col">Paid by</th><th scope="col">Reference</th><th scope="col" className="num">Amount</th></tr></thead>
            <tbody>
              {payments.map((payment) => (
                <tr key={payment.id}>
                  <td className="nowrap">{formatDate(payment.paid_at)}</td>
                  <td>{payment.plan_name}, {payment.billing_period === 'yearly' ? 'yearly' : 'monthly'}</td>
                  <td className="nowrap">{formatDate(payment.period_start)} – {formatDate(payment.period_end)}</td>
                  <td>{paymentMethodLabel[payment.method] || payment.method}</td>
                  <td>{payment.reference || '—'}</td>
                  <td className="num">{formatMoney(payment.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="admin-empty">No payments yet.</p>}
    </section>
  );
}
