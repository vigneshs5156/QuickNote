import { useState } from 'react';
import BillDialog from '../components/BillDialog';
import Icon from '../components/Icon';
import PeriodPicker from '../components/ui/PeriodPicker';
import { hasRole, useApp } from '../lib/appContext';
import { downloadCsv, formatDateTime, formatMoney, paymentLabel, periodRange, rangeLabel } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

export default function Bills() {
  const { user } = useApp();
  const isManager = hasRole(user, 'manager');
  // Customers → phone number link arrives with a search to run over the last 30 days.
  const [linkedSearch] = useState(() => {
    const value = sessionStorage.getItem('quicknote-bill-search') || '';
    sessionStorage.removeItem('quicknote-bill-search');
    return isManager ? value : '';
  });
  const [period, setPeriod] = useState(linkedSearch ? '30d' : 'today');
  const [range, setRange] = useState(() => periodRange(linkedSearch ? '30d' : 'today'));
  const [search, setSearch] = useState(linkedSearch);
  const [query, setQuery] = useState(linkedSearch);
  const [status, setStatus] = useState('all');
  const [selected, setSelected] = useState(null);
  const { data, error, loading, setData } = useApi(() => api.bills({ start: range[0], end: range[1], q: query, status }), [range[0], range[1], query, status]);
  const bills = data?.bills || [];
  const paid = bills.filter((bill) => bill.status === 'paid');
  const totals = paid.reduce((sum, bill) => ({ total: sum.total + bill.total, profit: sum.profit + (bill.profit || 0) }), { total: 0, profit: 0 });

  function exportCsv() {
    const header = ['Bill', 'Date & time', 'Cashier', 'Customer', 'Items', 'Subtotal', 'Discount', 'GST', 'Total', 'Payment', 'Status'];
    if (isManager) header.push('Cost', 'Profit');
    downloadCsv(`bills-${range[0]}-to-${range[1]}.csv`, [header, ...bills.map((bill) => {
      const row = [
        bill.id, formatDateTime(bill.created_at), bill.cashier_name, bill.customer_phone || '',
        bill.items.map((item) => `${item.quantity} ${item.unit} ${item.name}`).join('; '),
        (bill.subtotal / 100).toFixed(2), (bill.discount / 100).toFixed(2), (bill.tax_total / 100).toFixed(2), (bill.total / 100).toFixed(2),
        bill.payments.map((p) => `${paymentLabel[p.method]} ${(p.amount / 100).toFixed(2)}`).join(' + '), bill.status,
      ];
      if (isManager) row.push((bill.cost_total / 100).toFixed(2), (bill.profit / 100).toFixed(2));
      return row;
    })]);
  }

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Bills</h1>
          <p>{isManager ? `All bills for ${rangeLabel(range[0], range[1])}.` : 'Bills from today and yesterday, to reprint.'}</p>
        </div>
        <div className="admin-actions">
          {isManager && <button type="button" className="primary-button" disabled={!bills.length} onClick={exportCsv}><Icon name="download" size={16} /> Export CSV</button>}
        </div>
      </div>
      {isManager ? (
        <PeriodPicker period={period} range={range} onChange={(id, next) => { setPeriod(id); setRange(next); }} />
      ) : (
        <div className="admin-toolbar">
          <div className="segmented" role="group" aria-label="Day">
            {['today', 'yesterday'].map((id) => (
              <button key={id} type="button" aria-pressed={period === id} onClick={() => { setPeriod(id); setRange(periodRange(id)); }}>{id === 'today' ? 'Today' : 'Yesterday'}</button>
            ))}
          </div>
        </div>
      )}

      <section className="admin-card">
        <div className="admin-card-heading">
          <div>
            <h2>{bills.length} {bills.length === 1 ? 'bill' : 'bills'}</h2>
            <p>{paid.length} paid · {formatMoney(totals.total)}{isManager ? ` · profit ${formatMoney(totals.profit)}` : ''}{data?.truncated ? ' · showing the latest 2,000' : ''}</p>
          </div>
          <form className="bills-filters" onSubmit={(event) => { event.preventDefault(); setQuery(search.trim()); }}>
            <label className="search-box admin-search">
              <Icon name="search" size={18} />
              <span className="visually-hidden">Search bills</span>
              <input type="search" value={search} onChange={(event) => { setSearch(event.target.value); if (!event.target.value) setQuery(''); }} placeholder="Bill no., item or phone" />
            </label>
            <select className="select" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status">
              <option value="all">All</option><option value="paid">Paid</option><option value="void">Cancelled</option>
            </select>
          </form>
        </div>
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {loading && !data ? <p className="admin-empty" role="status">Loading bills…</p> : bills.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Bill</th><th scope="col">Time</th><th scope="col">Cashier</th><th scope="col">Customer</th>
                  <th scope="col" className="num">Items</th><th scope="col">Paid by</th><th scope="col" className="num">Total</th>
                  {isManager && <th scope="col" className="num">Profit</th>}
                </tr>
              </thead>
              <tbody>
                {bills.map((bill) => (
                  <tr key={bill.id} className={bill.status === 'void' ? 'is-void-row' : ''}>
                    <td><button type="button" className="link-button" onClick={() => setSelected(bill)}>#{bill.id}</button>{bill.status === 'void' && <span className="badge is-error">Cancelled</span>}</td>
                    <td className="nowrap">{formatDateTime(bill.created_at)}</td>
                    <td>{bill.cashier_name}</td>
                    <td>{bill.customer_phone ? [bill.customer_name, bill.customer_phone].filter(Boolean).join(' · ') : '—'}</td>
                    <td className="num">{bill.items.length}</td>
                    <td>{bill.payments.map((p) => paymentLabel[p.method]).join(' + ')}</td>
                    <td className="num">{formatMoney(bill.total)}</td>
                    {isManager && <td className="num">{bill.status === 'paid' ? formatMoney(bill.profit) : '—'}{bill.cost_missing && <span className="cost-flag" title="Some items have no cost price"> *</span>}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{query ? 'No bills match your search.' : 'No bills in this period.'}</p>}
      </section>
      <BillDialog bill={selected} onClose={() => setSelected(null)}
        onChanged={(updated) => { setSelected(updated); setData((current) => ({ ...current, bills: current.bills.map((b) => (b.id === updated.id ? updated : b)) })); }} />
    </>
  );
}
