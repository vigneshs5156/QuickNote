import { useState } from 'react';
import Icon from '../components/Icon';
import { downloadCsv, formatDateTime, formatMoney } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

export default function Customers() {
  const [search, setSearch] = useState('');
  const { data, loading, error } = useApi(() => api.customers(search.trim()), [search]);
  const customers = data || [];

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Customers</h1>
          <p>Everyone who gave a phone number at the counter, by total spend.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" disabled={!customers.length} onClick={() => downloadCsv('customers.csv', [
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
              <thead><tr><th scope="col">Phone</th><th scope="col">Name</th><th scope="col" className="num">Visits</th><th scope="col" className="num">Total spent</th><th scope="col" className="num">Average bill</th><th scope="col">Last visit</th></tr></thead>
              <tbody>
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td><a className="link-button" href={`#/bills`} onClick={() => sessionStorage.setItem('quicknote-bill-search', c.phone)}>{c.phone}</a></td>
                    <td>{c.name || '—'}</td>
                    <td className="num">{c.visits}</td>
                    <td className="num">{formatMoney(c.total_spent)}</td>
                    <td className="num">{c.visits ? formatMoney(Math.round(c.total_spent / c.visits)) : '—'}</td>
                    <td className="nowrap">{c.last_visit ? formatDateTime(c.last_visit) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{loading ? 'Loading…' : search ? 'No customers match.' : 'No customers yet. Enter a phone number at billing to start a customer list.'}</p>}
      </section>
    </>
  );
}
