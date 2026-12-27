import { useEffect, useState } from 'react';
import Icon from '../../components/Icon';
import Dialog from '../../components/ui/Dialog';
import { actionLabel, describeDetail } from '../../lib/activity';
import {
  formatCount, formatDate, formatDateTime, formatMoney, formatMoneyWhole, paymentMethodLabel, planStateLabel, roleLabel, toPaise,
} from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { adminApi } from '../../services/api';

const PLAN_TONE = { trial: 'is-warning', paid: 'is-success', grace: 'is-error', free: '' };

function PlanBadge({ name, state, endsAt }) {
  return (
    <>
      {name} <span className={`badge ${PLAN_TONE[state]}`}>{planStateLabel[state]}</span>
      {endsAt && <small className="line-meta">{state === 'grace' ? 'pay by' : 'until'} {formatDate(endsAt)}</small>}
    </>
  );
}

function StatusBadge({ status }) {
  return status === 'active' ? <span className="badge is-success">Active</span> : <span className="badge is-error">Suspended</span>;
}

export default function Stores() {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('all');
  const [openId, setOpenId] = useState(null);
  const overview = useApi(() => adminApi.overview(), []);
  const { data, error, loading, reload } = useApi(() => adminApi.stores({ q, status }), [q, status]);
  const stores = data?.stores || [];
  const o = overview.data;

  const changed = () => { reload(); overview.reload(); };

  return (
    <>
      <div className="page-heading">
        <h1>Stores</h1>
        <p>Every shop on QuickNote. Open one to see its details, suspend or reactivate it, or help a locked-out owner.</p>
      </div>
      {o && (
        <section className="kpi-grid admin-kpis" aria-label="Platform figures">
          <Kpi label="Stores" value={formatCount(o.stores)} hint={`${formatCount(o.new_last_7_days)} new this week`} />
          <Kpi label="Active" value={formatCount(o.active)} hint={`${formatCount(o.suspended)} suspended`} />
          <Kpi label="Billing this week" value={formatCount(o.billing_last_7_days)} hint="Stores that made a bill" />
          <Kpi label="Paying" value={formatCount(o.paying)} hint={`${formatMoneyWhole(o.monthly_revenue)} a month`} />
          <Kpi label="On trial" value={formatCount(o.on_trial)} hint={`${formatCount(o.trials_ending_soon)} ending this week`} />
          <Kpi label="Bills, 30 days" value={formatCount(o.bills_last_30_days)} />
          <Kpi label="Sales, 30 days" value={formatMoneyWhole(o.sales_last_30_days)} hint="Across all stores" />
        </section>
      )}
      <section className="admin-card">
        <div className="admin-card-heading">
          <div>
            <h2>{stores.length} {stores.length === 1 ? 'store' : 'stores'}</h2>
            <p>Newest first.{data?.truncated ? ' Showing the latest 500; search to find others.' : ''}</p>
          </div>
          <form className="bills-filters" onSubmit={(event) => { event.preventDefault(); setQ(search.trim()); }}>
            <label className="search-box admin-search">
              <Icon name="search" size={18} />
              <span className="visually-hidden">Search stores</span>
              <input type="search" value={search} onChange={(event) => { setSearch(event.target.value); if (!event.target.value) setQ(''); }}
                placeholder="Name, code, phone or owner" />
            </label>
            <select className="select" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status">
              <option value="all">All</option><option value="active">Active</option><option value="suspended">Suspended</option>
            </select>
          </form>
        </div>
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {loading && !data ? <p className="admin-empty" role="status">Loading stores…</p> : stores.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Store</th><th scope="col">Owner</th><th scope="col">Plan</th><th scope="col">Status</th>
                  <th scope="col" className="num">Staff</th><th scope="col" className="num">Products</th>
                  <th scope="col" className="num">Bills, 30 days</th><th scope="col" className="num">Sales, 30 days</th>
                  <th scope="col">Last bill</th><th scope="col">Joined</th>
                </tr>
              </thead>
              <tbody>
                {stores.map((store) => (
                  <tr key={store.id} className={store.status === 'suspended' ? 'is-void-row' : ''}>
                    <td>
                      <button type="button" className="link-button" onClick={() => setOpenId(store.id)}>{store.name}</button>
                      <small className="line-meta">{store.code}{store.phone && ` · ${store.phone}`}</small>
                    </td>
                    <td>{store.owner_name || '—'}{store.owner_username && <small className="line-meta">{store.owner_username}</small>}</td>
                    <td className="nowrap"><PlanBadge name={store.plan_name} state={store.plan_state} endsAt={store.plan_ends_at} /></td>
                    <td><StatusBadge status={store.status} /></td>
                    <td className="num">{store.staff}</td>
                    <td className="num">{formatCount(store.products)}</td>
                    <td className="num">{formatCount(store.bills_last_30_days)}</td>
                    <td className="num">{formatMoneyWhole(store.sales_last_30_days)}</td>
                    <td className="nowrap">{store.last_bill_at ? formatDateTime(store.last_bill_at) : 'Never'}</td>
                    <td className="nowrap">{formatDate(store.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{q || status !== 'all' ? 'No stores match.' : 'No stores yet. Shops appear here when they sign up.'}</p>}
      </section>
      <StoreDialog storeId={openId} onClose={() => setOpenId(null)} onChanged={changed} />
    </>
  );
}

function Kpi({ label, value, hint }) {
  return (
    <div className="kpi-card">
      <p className="kpi-label">{label}</p>
      <p className="kpi-value">{value}</p>
      {hint && <p className="kpi-hint">{hint}</p>}
    </div>
  );
}

function StoreDialog({ storeId, onClose, onChanged }) {
  const [store, setStore] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    setStore(null);
    setError('');
    if (storeId) adminApi.store(storeId).then(setStore).catch((err) => setError(err.message));
  }, [storeId]);

  const updated = (next) => { setStore(next); onChanged(); };

  return (
    <Dialog open={Boolean(storeId)} title={store ? store.name : 'Store'} onClose={onClose} wide>
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      {!store ? !error && <p className="admin-empty" role="status">Loading…</p> : (
        <div className="form-stack store-detail">
          <StatusPanel store={store} onUpdated={updated} />
          <dl className="detail-list">
            <dt>Store code</dt><dd>{store.code}</dd>
            <dt>Owner</dt><dd>{store.owner_name ? `${store.owner_name} (${store.owner_username})` : '—'}</dd>
            <dt>Phone</dt><dd>{store.phone || '—'}</dd>
            <dt>Address</dt><dd>{store.address || '—'}</dd>
            <dt>GSTIN</dt><dd>{store.gstin || '—'}</dd>
            <dt>Joined</dt><dd>{formatDateTime(store.created_at)}</dd>
            <dt>Bills</dt><dd>{formatCount(store.total_bills)} in all, {formatCount(store.bills_last_30_days)} in the last 30 days</dd>
            <dt>Sales</dt><dd>{formatMoneyWhole(store.total_sales)} in all, {formatMoneyWhole(store.sales_last_30_days)} in the last 30 days</dd>
            <dt>Last bill</dt><dd>{store.last_bill_at ? formatDateTime(store.last_bill_at) : 'Never'}</dd>
          </dl>
          <SubscriptionPanel store={store} onUpdated={updated} />
          <NotesForm store={store} onUpdated={updated} />
          <StaffList store={store} />
          <section>
            <h3 className="detail-heading">Recent activity in the store</h3>
            {store.activity.length ? (
              <ul className="activity-list">
                {store.activity.map((entry) => (
                  <li key={entry.id}>
                    <span className="nowrap">{formatDateTime(entry.created_at)}</span>
                    <span><strong>{actionLabel(entry.action)}</strong> · {entry.user_name}<small className="line-meta">{describeDetail(entry.detail)}</small></span>
                  </li>
                ))}
              </ul>
            ) : <p className="hint">Nothing yet.</p>}
          </section>
        </div>
      )}
    </Dialog>
  );
}

function StatusPanel({ store, onUpdated }) {
  const [suspending, setSuspending] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function run(action) {
    setBusy(true);
    setError('');
    try {
      onUpdated(await action());
      setSuspending(false);
      setReason('');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (store.status === 'suspended') {
    return (
      <div className="status-panel is-suspended">
        <p><StatusBadge status="suspended" /> since {formatDateTime(store.status_changed_at)}. Reason: {store.status_reason}</p>
        <p className="hint">Nobody in this store can sign in. Their data is kept.</p>
        {error && <p className="form-message is-error" role="alert">{error}</p>}
        <div className="admin-actions">
          <button type="button" className="primary-button" disabled={busy}
            onClick={() => run(() => adminApi.reactivate(store.id))}>{busy ? 'Please wait…' : 'Reactivate store'}</button>
        </div>
      </div>
    );
  }
  return (
    <div className="status-panel">
      <p><StatusBadge status="active" /> Staff can sign in and bill.</p>
      {suspending ? (
        <form className="form-stack" onSubmit={(event) => { event.preventDefault(); run(() => adminApi.suspend(store.id, reason)); }}>
          <label className="field">
            <span>Why are you suspending it? (only admins see this)</span>
            <input required minLength={3} maxLength={300} autoFocus value={reason} onChange={(event) => setReason(event.target.value)} placeholder="e.g. Subscription unpaid since 1 March" />
          </label>
          <p className="hint">Everyone in {store.name} is signed out at once and can't sign in until you reactivate the store.</p>
          {error && <p className="form-message is-error" role="alert">{error}</p>}
          <div className="admin-actions">
            <button type="button" className="secondary-button" onClick={() => { setSuspending(false); setError(''); }}>Cancel</button>
            <button type="submit" className="danger-button" disabled={busy}>{busy ? 'Please wait…' : 'Suspend store'}</button>
          </div>
        </form>
      ) : (
        <div className="admin-actions">
          <button type="button" className="secondary-button" onClick={() => setSuspending(true)}>Suspend…</button>
        </div>
      )}
    </div>
  );
}

function NotesForm({ store, onUpdated }) {
  const [notes, setNotes] = useState(store.notes);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      onUpdated(await adminApi.saveNotes(store.id, notes));
      setMessage({ tone: 'success', text: 'Saved.' });
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={save}>
      <label className="field">
        <span>Notes (only admins see these)</span>
        <textarea rows={3} maxLength={5000} value={notes} onChange={(event) => { setNotes(event.target.value); setMessage(null); }}
          placeholder="Plan, payment dates, who to call…" />
      </label>
      {message && <p className={`form-message is-${message.tone}`} role="status">{message.text}</p>}
      <div className="admin-actions">
        <button type="submit" className="secondary-button" disabled={busy || notes === store.notes}>{busy ? 'Saving…' : 'Save notes'}</button>
      </div>
    </form>
  );
}

function StaffList({ store }) {
  const [reset, setReset] = useState(null); // { full_name, username, password }
  const [error, setError] = useState('');

  async function resetPassword(user) {
    if (!window.confirm(`Reset the password for ${user.full_name} (${user.username})? They are signed out everywhere and must use the temporary password.`)) return;
    setError('');
    try {
      const result = await adminApi.resetPassword(store.id, user.id);
      setReset({ ...result, full_name: user.full_name });
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section>
      <h3 className="detail-heading">Staff</h3>
      {reset && (
        <div className="status-panel" role="status">
          <p>Temporary password for {reset.full_name}. Give it to them now; it isn't shown again.</p>
          <p className="temp-password">{reset.password}</p>
          <p className="hint">They sign in with store code <strong>{store.code}</strong>, username <strong>{reset.username}</strong> and this password, then change it under Settings.</p>
        </div>
      )}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="table-scroll">
        <table className="data-table">
          <thead><tr><th scope="col">Name</th><th scope="col">Username</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
          <tbody>
            {store.users.map((user) => (
              <tr key={user.id} className={user.active ? '' : 'is-void-row'}>
                <td>{user.full_name}</td>
                <td>{user.username}</td>
                <td>{roleLabel[user.role]}</td>
                <td>{user.active ? <span className="badge is-success">Active</span> : <span className="badge">Disabled</span>}</td>
                <td className="row-actions"><button type="button" className="text-button" onClick={() => resetPassword(user)}>Reset password</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function SubscriptionPanel({ store, onUpdated }) {
  const [mode, setMode] = useState(null); // null | 'payment' | 'plan'
  const plans = useApi(() => adminApi.plans(), []);
  const done = (next) => { onUpdated(next); setMode(null); };
  return (
    <section className="status-panel">
      <h3 className="detail-heading">Plan</h3>
      <p><PlanBadge name={store.plan_name} state={store.plan_state} endsAt={store.plan_ends_at} /></p>
      {store.plan_state === 'free' && store.paid_until && <p className="hint">Last paid period ended {formatDate(store.paid_until)}.</p>}
      {mode === null && (
        <div className="admin-actions">
          <button type="button" className="secondary-button" onClick={() => setMode('payment')}>Record a payment…</button>
          <button type="button" className="secondary-button" onClick={() => setMode('plan')}>Set plan…</button>
        </div>
      )}
      {mode === 'payment' && plans.data && <PaymentForm store={store} plans={plans.data} onCancel={() => setMode(null)} onDone={done} />}
      {mode === 'plan' && plans.data && <SetPlanForm store={store} plans={plans.data} onCancel={() => setMode(null)} onDone={done} />}
      {store.payments.length > 0 && (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th scope="col">Paid on</th><th scope="col">Plan</th><th scope="col">Covers</th><th scope="col">Method</th><th scope="col" className="num">Amount</th></tr></thead>
            <tbody>
              {store.payments.map((payment) => (
                <tr key={payment.id}>
                  <td className="nowrap">{formatDate(payment.paid_at)}</td>
                  <td>{payment.plan_name}, {payment.billing_period}</td>
                  <td className="nowrap">{formatDate(payment.period_start)} – {formatDate(payment.period_end)}</td>
                  <td>{paymentMethodLabel[payment.method] || payment.method}<small className="line-meta">{[payment.reference, payment.recorded_by && `by ${payment.recorded_by}`].filter(Boolean).join(' · ')}</small></td>
                  <td className="num">{formatMoney(payment.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function PlanSelect({ plans, value, onChange }) {
  return (
    <select className="select" required value={value} onChange={onChange}>
      <option value="">Choose…</option>
      {plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}{plan.offered ? '' : ' (hidden)'}</option>)}
    </select>
  );
}

function PaymentForm({ store, plans, onCancel, onDone }) {
  const paidPlans = plans.filter((plan) => plan.monthly_price || plan.yearly_price);
  const first = paidPlans.find((plan) => plan.id === store.plan_id) || paidPlans[0];
  const [form, setForm] = useState({ plan_id: first?.id || '', billing_period: store.billing_period, amount: '', method: 'upi', reference: '', note: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const plan = paidPlans.find((entry) => String(entry.id) === String(form.plan_id));
  const listPrice = plan ? (form.billing_period === 'yearly' ? plan.yearly_price : plan.monthly_price) : 0;
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    const amount = form.amount.trim() === '' ? listPrice : toPaise(form.amount);
    if (amount == null) {
      setError('Enter the amount received in rupees.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      onDone(await adminApi.recordPayment(store.id, { ...form, plan_id: Number(form.plan_id), amount }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <div className="form-grid">
        <label className="field"><span>Plan</span><PlanSelect plans={paidPlans} value={form.plan_id} onChange={set('plan_id')} /></label>
        <label className="field">
          <span>Period</span>
          <select className="select" value={form.billing_period} onChange={set('billing_period')}><option value="monthly">1 month</option><option value="yearly">1 year</option></select>
        </label>
        <label className="field"><span>Amount received (₹)</span><input inputMode="decimal" value={form.amount} onChange={set('amount')} placeholder={listPrice ? String(listPrice / 100) : ''} /></label>
        <label className="field">
          <span>How they paid</span>
          <select className="select" value={form.method} onChange={set('method')}>
            {['upi', 'bank', 'cash', 'cheque'].map((method) => <option key={method} value={method}>{paymentMethodLabel[method]}</option>)}
          </select>
        </label>
        <label className="field"><span>Reference (UTR, receipt no.)</span><input maxLength={120} value={form.reference} onChange={set('reference')} /></label>
        <label className="field"><span>Note</span><input maxLength={300} value={form.note} onChange={set('note')} /></label>
      </div>
      <p className="hint">This extends the plan exactly as an online payment would. Leave the amount empty to use the list price.</p>
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="admin-actions">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Record payment'}</button>
      </div>
    </form>
  );
}

function SetPlanForm({ store, plans, onCancel, onDone }) {
  const [form, setForm] = useState({ plan_id: store.plan_id || '', active_until: '', reason: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onDone(await adminApi.setPlan(store.id, { ...form, plan_id: Number(form.plan_id) }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <div className="form-grid">
        <label className="field"><span>Plan</span><PlanSelect plans={plans} value={form.plan_id} onChange={set('plan_id')} /></label>
        <label className="field"><span>Active until (end of the day, Indian time)</span><input required type="date" value={form.active_until} onChange={set('active_until')} /></label>
        <label className="field span-2"><span>Why (only admins see this)</span><input required minLength={3} maxLength={300} value={form.reason} onChange={set('reason')} placeholder="e.g. Free month for the festival offer" /></label>
      </div>
      <p className="hint">No payment is recorded. Use this for offers, extensions and fixing mistakes.</p>
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="admin-actions">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Set plan'}</button>
      </div>
    </form>
  );
}
