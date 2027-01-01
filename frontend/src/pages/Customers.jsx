import { useState } from 'react';
import Icon from '../components/Icon';
import Dialog from '../components/ui/Dialog';
import { CollectDialog, LedgerDialog } from '../components/Khata';
import { reminderLink } from '../lib/khata';
import { useApp } from '../lib/appContext';
import { downloadCsv, formatDateTime, formatMoney, toPaise, toRupeeText } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

export default function Customers() {
  const { settings } = useApp();
  const [search, setSearch] = useState('');
  const [owing, setOwing] = useState(false);
  const { data, loading, error, reload } = useApi(() => api.customers(search.trim(), owing), [search, owing]);
  const [editing, setEditing] = useState(null); // null | 'new' | customer
  const [collecting, setCollecting] = useState(null);
  const [ledger, setLedger] = useState(null);
  const customers = data || [];
  const owed = customers.reduce((sum, c) => sum + Math.max(0, c.balance), 0);

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Customers</h1>
          <p>Everyone who gave a phone number at the counter, plus anyone you add here, by total spend.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Add customer</button>
          <button type="button" className="secondary-button" disabled={!customers.length} onClick={() => downloadCsv('customers.csv', [
            ['Phone', 'Name', 'Visits', 'Total spent', 'Last visit', 'Khata balance', 'Credit limit'],
            ...customers.map((c) => [c.phone, c.name, c.visits, (c.total_spent / 100).toFixed(2), c.last_visit ? formatDateTime(c.last_visit) : '',
              (c.balance / 100).toFixed(2), c.credit_limit === null ? '' : (c.credit_limit / 100).toFixed(2)]),
          ])}><Icon name="download" size={16} /> Export CSV</button>
        </div>
      </div>
      <section className="admin-card">
        <div className="admin-card-heading">
          <div><h2>{customers.length} {customers.length === 1 ? 'customer' : 'customers'}</h2><p>{owing ? `${formatMoney(owed)} owed on khata in total.` : 'Visits and spend count paid bills only.'}</p></div>
          <div className="segmented" role="group" aria-label="Show">
            <button type="button" aria-pressed={!owing} onClick={() => setOwing(false)}>All</button>
            <button type="button" aria-pressed={owing} onClick={() => setOwing(true)}>Owing (khata)</button>
          </div>
          <label className="search-box admin-search">
            <Icon name="search" size={18} />
            <span className="visually-hidden">Search customers</span>
            <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Phone or name" />
          </label>
        </div>
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {customers.length ? (
          <div className="table-scroll">
            <table className="data-table stack-table">
              <thead><tr><th scope="col">Phone</th><th scope="col">Name</th><th scope="col" className="num">Visits</th><th scope="col" className="num">Total spent</th><th scope="col" className="num">Average bill</th><th scope="col">Last visit</th><th scope="col" className="num">Khata</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td data-label="Phone"><a className="link-button" href={`#/bills`} onClick={() => sessionStorage.setItem('quicknote-bill-search', c.phone)}>{c.phone}</a></td>
                    <td data-label="Name">{c.name || '—'}</td>
                    <td data-label="Visits" className="num">{c.visits}</td>
                    <td data-label="Total spent" className="num">{formatMoney(c.total_spent)}</td>
                    <td data-label="Average bill" className="num">{c.visits ? formatMoney(Math.round(c.total_spent / c.visits)) : '—'}</td>
                    <td data-label="Last visit" className="nowrap">{c.last_visit ? formatDateTime(c.last_visit) : '—'}</td>
                    <td data-label="Khata" className="num">
                      {c.balance ? <strong className={c.balance > 0 ? 'is-loss' : ''}>{formatMoney(c.balance)}</strong> : '—'}
                      {c.credit_limit !== null && <small className="line-meta">limit {formatMoney(c.credit_limit)}</small>}
                    </td>
                    <td className="row-actions">
                      {c.balance > 0 && <button type="button" className="text-button" onClick={() => setCollecting(c)}>Collect</button>}
                      {c.balance > 0 && <a className="text-button" href={reminderLink(c, settings.name)} target="_blank" rel="noopener noreferrer">Remind</a>}
                      {(c.credit_limit !== null || c.balance !== 0) && <button type="button" className="text-button" onClick={() => setLedger(c)}>Khata</button>}
                      <button type="button" className="text-button" onClick={() => setEditing(c)}>Edit</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{loading ? 'Loading…' : search ? 'No customers match.' : 'No customers yet. Add one, or enter a phone number at billing.'}</p>}
      </section>
      <Dialog open={Boolean(editing)} title={editing === 'new' ? 'Add customer' : 'Edit customer'} onClose={() => setEditing(null)}>
        {editing && <CustomerForm key={editing === 'new' ? 'new' : editing.id} customer={editing === 'new' ? null : editing}
          onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
      </Dialog>
      <CollectDialog customer={collecting} onClose={() => setCollecting(null)} onCollected={() => { setCollecting(null); reload(); }} />
      <LedgerDialog customer={ledger} onClose={() => setLedger(null)} />
    </>
  );
}

function CustomerForm({ customer, onCancel, onSaved }) {
  const [phone, setPhone] = useState(customer?.phone || '');
  const [name, setName] = useState(customer?.name || '');
  const [limit, setLimit] = useState(toRupeeText(customer?.credit_limit));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (!/^\+?\d{6,15}$/.test(phone)) { setError('Enter a phone number of 6 to 15 digits, e.g. 9876543210.'); return; }
    const creditLimit = limit.trim() === '' ? null : toPaise(limit);
    if (limit.trim() !== '' && creditLimit === null) { setError('Enter the credit limit in rupees, e.g. 2000.'); return; }
    setError('');
    setBusy(true);
    try {
      if (customer) await api.updateCustomer(customer.id, { phone, name, credit_limit: creditLimit });
      else await api.addCustomer({ phone, name, credit_limit: creditLimit });
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <label className="field"><span>Phone number</span>
        <input required autoFocus inputMode="tel" maxLength={16} value={phone} onChange={(event) => setPhone(event.target.value.replace(/[^\d+]/g, ''))} placeholder="9876543210" />
      </label>
      <label className="field"><span>Name (optional)</span><input maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></label>
      <label className="field"><span>Khata credit limit (₹)</span>
        <input inputMode="decimal" value={limit} onChange={(event) => setLimit(event.target.value)} placeholder="Leave empty: no credit" />
        <small className="line-meta">The most this customer may owe. Bills can go on khata at the counter up to this amount.</small>
      </label>
      {customer && customer.visits > 0 && <p className="hint">Changing the phone number keeps this customer's {customer.visits} past bills linked to them.</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !phone}>{busy ? 'Saving…' : customer ? 'Save changes' : 'Add customer'}</button>
      </div>
    </form>
  );
}
