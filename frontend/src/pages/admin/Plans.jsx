import { useState } from 'react';
import Icon from '../../components/Icon';
import Dialog from '../../components/ui/Dialog';
import { formatLimit, formatMoneyWhole, toPaise } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { adminApi } from '../../services/api';

/** The plans stores choose from. Changes reach every store on the plan at once; prices apply from the next payment. */
export default function Plans() {
  const { data, error, loading, reload } = useApi(() => adminApi.plans(), []);
  const [editing, setEditing] = useState(null); // null | 'new' | plan

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Plans</h1>
          <p>Prices include GST. A new limit applies to every store on the plan straight away; a new price from its next payment.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Add plan</button>
        </div>
      </div>
      <section className="admin-card">
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {loading && !data ? <p className="admin-empty" role="status">Loading…</p> : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Plan</th><th scope="col" className="num">Monthly</th><th scope="col" className="num">Yearly</th>
                  <th scope="col" className="num">Staff</th><th scope="col" className="num">Products</th><th scope="col">Voice</th>
                  <th scope="col">Offered</th><th scope="col" className="num">Stores on it</th><th scope="col"><span className="visually-hidden">Edit</span></th>
                </tr>
              </thead>
              <tbody>
                {(data || []).map((plan) => (
                  <tr key={plan.id} className={plan.offered ? '' : 'is-void-row'}>
                    <td><span className="item-name">{plan.name}</span><small className="line-meta">{plan.code}{plan.description && ` · ${plan.description}`}</small></td>
                    <td className="num">{formatMoneyWhole(plan.monthly_price)}</td>
                    <td className="num">{formatMoneyWhole(plan.yearly_price)}</td>
                    <td className="num">{formatLimit(plan.max_users)}</td>
                    <td className="num">{formatLimit(plan.max_products)}</td>
                    <td>{plan.voice_entry ? 'Yes' : 'No'}</td>
                    <td>{plan.offered ? 'Yes' : 'Hidden'}</td>
                    <td className="num">{plan.stores}</td>
                    <td className="row-actions"><button type="button" className="text-button" onClick={() => setEditing(plan)}>Edit</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="hint">Free is where stores go when a trial or paid plan ends, so it stays free. Hide a plan to stop new stores choosing it; stores already on it keep it.</p>
      </section>
      <Dialog open={Boolean(editing)} title={editing === 'new' ? 'Add plan' : `Edit ${editing?.name}`} onClose={() => setEditing(null)}>
        {editing && <PlanForm plan={editing === 'new' ? null : editing} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
      </Dialog>
    </>
  );
}

const rupees = (paise) => (paise ? String(paise / 100) : '0');

function PlanForm({ plan, onCancel, onSaved }) {
  const [form, setForm] = useState({
    code: plan?.code || '', name: plan?.name || '', description: plan?.description || '',
    monthly_price: rupees(plan?.monthly_price), yearly_price: rupees(plan?.yearly_price),
    max_users: plan?.max_users ?? '', max_products: plan?.max_products ?? '',
    voice_entry: plan?.voice_entry ?? true, offered: plan?.offered ?? true, sort_order: plan?.sort_order ?? 10,
  });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });
  const isFree = plan?.code === 'free';

  async function submit(event) {
    event.preventDefault();
    const monthly = toPaise(form.monthly_price);
    const yearly = toPaise(form.yearly_price);
    if (monthly == null || yearly == null) {
      setError('Enter both prices in rupees (0 for free).');
      return;
    }
    const limit = (value) => (String(value).trim() === '' ? null : Number(value));
    const data = {
      name: form.name, description: form.description, monthly_price: monthly, yearly_price: yearly,
      max_users: limit(form.max_users), max_products: limit(form.max_products), voice_entry: form.voice_entry,
      offered: form.offered, sort_order: Number(form.sort_order) || 0,
    };
    setBusy(true);
    setError('');
    try {
      if (plan) await adminApi.updatePlan(plan.id, data);
      else await adminApi.createPlan({ ...data, code: form.code });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      {!plan && <label className="field"><span>Code (lower-case, e.g. "business"; can't be changed)</span><input required pattern="[a-z0-9\-]+" minLength={2} maxLength={20} autoCapitalize="none" value={form.code} onChange={set('code')} /></label>}
      <label className="field"><span>Name</span><input required maxLength={40} value={form.name} onChange={set('name')} /></label>
      <label className="field"><span>Description (shown to shops)</span><input maxLength={300} value={form.description} onChange={set('description')} /></label>
      <div className="form-grid">
        <label className="field"><span>Monthly price (₹, incl. GST)</span><input inputMode="decimal" disabled={isFree} value={form.monthly_price} onChange={set('monthly_price')} /></label>
        <label className="field"><span>Yearly price (₹, incl. GST)</span><input inputMode="decimal" disabled={isFree} value={form.yearly_price} onChange={set('yearly_price')} /></label>
        <label className="field"><span>Staff accounts (empty: no limit)</span><input type="number" min={1} value={form.max_users} onChange={set('max_users')} /></label>
        <label className="field"><span>Products on sale (empty: no limit)</span><input type="number" min={1} value={form.max_products} onChange={set('max_products')} /></label>
        <label className="field"><span>Order on the plans page</span><input type="number" value={form.sort_order} onChange={set('sort_order')} /></label>
      </div>
      <label className="switch"><input type="checkbox" checked={form.voice_entry} onChange={set('voice_entry')} /><span>Voice entry included</span></label>
      <label className="switch"><input type="checkbox" checked={form.offered} onChange={set('offered')} /><span>Offered to stores</span></label>
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : plan ? 'Save' : 'Add plan'}</button>
      </div>
    </form>
  );
}
