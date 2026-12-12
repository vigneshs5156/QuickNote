import { useState } from 'react';
import Icon from '../components/Icon';
import Dialog from '../components/ui/Dialog';
import { downloadCsv, formatDateTime, formatMoney } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

export default function Customers() {
  const [search, setSearch] = useState('');
  const { data, loading, error, reload } = useApi(() => api.customers(search.trim()), [search]);
  const [editing, setEditing] = useState(null); // null | 'new' | customer
  const customers = data || [];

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
            ['Phone', 'Name', 'Visits', 'Total spent', 'Last visit'],
            ...customers.map((c) => [c.phone, c.name, c.visits, (c.total_spent / 100).toFixed(2), c.last_visit ? formatDateTime(c.last_visit) : '']),
          ])}><Icon name="download" size={16} /> Export CSV</button>
        </div>
      </div>
      <section className="admin-card">
        <div className="admin-card-heading">
          <div><h2>{customers.length} {customers.length === 1 ? 'customer' : 'customers'}</h2><p>Visits and spend count paid bills only.</p></div>
          <label className="search-box admin-search">
            <Icon name="search" size={18} />
            <span className="visually-hidden">Search customers</span>
            <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Phone or name" />
          </label>
        </div>
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {customers.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th scope="col">Phone</th><th scope="col">Name</th><th scope="col" className="num">Visits</th><th scope="col" className="num">Total spent</th><th scope="col" className="num">Average bill</th><th scope="col">Last visit</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td><a className="link-button" href={`#/bills`} onClick={() => sessionStorage.setItem('quicknote-bill-search', c.phone)}>{c.phone}</a></td>
                    <td>{c.name || '—'}</td>
                    <td className="num">{c.visits}</td>
                    <td className="num">{formatMoney(c.total_spent)}</td>
                    <td className="num">{c.visits ? formatMoney(Math.round(c.total_spent / c.visits)) : '—'}</td>
                    <td className="nowrap">{c.last_visit ? formatDateTime(c.last_visit) : '—'}</td>
                    <td className="row-actions"><button type="button" className="text-button" onClick={() => setEditing(c)}>Edit</button></td>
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
    </>
  );
}

function CustomerForm({ customer, onCancel, onSaved }) {
  const [phone, setPhone] = useState(customer?.phone || '');
  const [name, setName] = useState(customer?.name || '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (!/^\+?\d{6,15}$/.test(phone)) { setError('Enter a phone number of 6 to 15 digits, e.g. 9876543210.'); return; }
    setError('');
    setBusy(true);
    try {
      if (customer) await api.updateCustomer(customer.id, { phone, name });
      else await api.addCustomer({ phone, name });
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
      {customer && customer.visits > 0 && <p className="hint">Changing the phone number keeps this customer's {customer.visits} past bills linked to them.</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !phone}>{busy ? 'Saving…' : customer ? 'Save changes' : 'Add customer'}</button>
      </div>
    </form>
  );
}
