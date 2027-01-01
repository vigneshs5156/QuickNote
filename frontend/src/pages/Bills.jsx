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
  const { data, error, loading, reload } = useApi(() => api.bills({ start: range[0], end: range[1], q: query, status }), [range[0], range[1], query, status]);
  const bills = data?.bills || [];
  const paid = bills.filter((bill) => bill.status === 'paid');
  const totals = paid.reduce((sum, bill) => ({ total: sum.total + bill.total, profit: sum.profit + (bill.profit || 0) }), { total: 0, profit: 0 });

  function exportCsv() {
    const header = ['Bill', 'Invoice no', 'Date & time', 'Cashier', 'Customer', 'Items', 'Subtotal', 'Discount', 'GST', 'Total', 'Payment', 'Status', 'Refunded', 'Buyer GSTIN'];
    if (isManager) header.push('Cost', 'Profit');
    downloadCsv(`bills-${range[0]}-to-${range[1]}.csv`, [header, ...bills.map((bill) => {
      const row = [
        bill.number, bill.invoice_no || '', formatDateTime(bill.created_at), bill.cashier_name, bill.customer_phone || '',
        bill.items.map((item) => `${item.quantity} ${item.unit} ${item.name}`).join('; '),
        (bill.subtotal / 100).toFixed(2), (bill.discount / 100).toFixed(2), (bill.tax_total / 100).toFixed(2), (bill.total / 100).toFixed(2),
        bill.payments.map((p) => `${paymentLabel[p.method]} ${(p.amount / 100).toFixed(2)}`).join(' + '), bill.status,
        (bill.refunded / 100).toFixed(2), bill.buyer_gstin || '',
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
              <input type="search" value={search} onChange={(event) => { setSearch(event.target.value); if (!event.target.value) setQuery(''); }} placeholder="Bill no., invoice no., item or phone" />
            </label>
            <select className="select" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status">
              <option value="all">All</option><option value="paid">Paid</option><option value="void">Cancelled</option>
            </select>
          </form>
        </div>
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {loading && !data ? <p className="admin-empty" role="status">Loading bills…</p> : bills.length ? (
          <div className="table-scroll">
            <table className="data-table stack-table">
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
                    <td data-label="Bill"><button type="button" className="link-button" onClick={() => setSelected(bill)}>#{bill.number}</button>{bill.status === 'void' && <span className="badge is-error">Cancelled</span>}
                      {bill.refunded > 0 && <span className="badge is-warning">{bill.refunded >= bill.total ? 'Returned' : 'Part returned'}</span>}
                      {bill.buyer_gstin && <span className="badge">B2B</span>}
                      {bill.invoice_no && <small className="line-meta">{bill.invoice_no}</small>}</td>
                    <td data-label="Time" className="nowrap">{formatDateTime(bill.created_at)}</td>
                    <td data-label="Cashier">{bill.cashier_name}</td>
                    <td data-label="Customer">{bill.customer_phone ? [bill.customer_name, bill.customer_phone].filter(Boolean).join(' · ') : '—'}</td>
                    <td data-label="Items" className="num">{bill.items.length}</td>
                    <td data-label="Paid by">{bill.payments.map((p) => paymentLabel[p.method]).join(' + ')}</td>
                    <td data-label="Total" className="num">{formatMoney(bill.total)}</td>
                    {isManager && <td data-label="Profit" className="num">{bill.status === 'paid' ? formatMoney(bill.profit) : '—'}{bill.cost_missing && <span className="cost-flag" title="Some items have no cost price"> *</span>}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{query ? 'No bills match your search.' : 'No bills in this period.'}</p>}
      </section>
      {isManager && <ReturnsCard range={range} onOpenBill={async (id) => setSelected(await api.bill(id))} reloadKey={data} />}
      {isManager && <ShiftsCard range={range} />}
      <BillDialog bill={selected} onClose={() => setSelected(null)} onChanged={reload} />
    </>
  );
}

function ReturnsCard({ range, onOpenBill, reloadKey }) {
  const { data } = useApi(() => api.creditNotes(range[0], range[1]), [range[0], range[1], reloadKey]);
  const notes = data || [];
  const total = notes.reduce((sum, note) => sum + note.total, 0);
  return (
    <section className="admin-card">
      <div className="admin-card-heading"><div><h2>Returns</h2><p>{notes.length ? `${notes.length} credit ${notes.length === 1 ? 'note' : 'notes'} · ${formatMoney(total)} refunded` : 'Credit notes made in this period. Open a bill and choose Return items.'}</p></div></div>
      {notes.length > 0 && (
        <div className="table-scroll">
          <table className="data-table stack-table">
            <thead><tr><th scope="col">Credit note</th><th scope="col">Time</th><th scope="col">Against</th><th scope="col">By</th><th scope="col">Reason</th><th scope="col">Refund by</th><th scope="col" className="num">Refund</th></tr></thead>
            <tbody>
              {notes.map((note) => (
                <tr key={note.id}>
                  <td data-label="Credit note">{note.note_no}</td>
                  <td data-label="Time" className="nowrap">{formatDateTime(note.created_at)}</td>
                  <td data-label="Against"><button type="button" className="link-button" onClick={() => onOpenBill(note.bill_id)}>#{note.bill_number}</button></td>
                  <td data-label="By">{note.user_name}</td>
                  <td data-label="Reason">{note.reason}</td>
                  <td data-label="Refund by">{paymentLabel[note.refund_method]}</td>
                  <td data-label="Refund" className="num">{formatMoney(note.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ShiftsCard({ range }) {
  const { data } = useApi(() => api.shifts(range[0], range[1]), [range[0], range[1]]);
  const shifts = data || [];
  const short = shifts.reduce((sum, shift) => sum + Math.min(0, shift.difference ?? 0), 0);
  return (
    <section className="admin-card">
      <div className="admin-card-heading"><div><h2>Cash drawer shifts</h2><p>{shifts.length ? `${shifts.length} ${shifts.length === 1 ? 'shift' : 'shifts'}${short ? ` · ${formatMoney(-short)} short in total` : ''}` : 'Cashiers open and close shifts from the billing screen.'}</p></div></div>
      {shifts.length > 0 && (
        <div className="table-scroll">
          <table className="data-table stack-table">
            <thead><tr><th scope="col">Cashier</th><th scope="col">Opened</th><th scope="col">Closed</th><th scope="col" className="num">Bills</th><th scope="col" className="num">Cash expected</th><th scope="col" className="num">Counted</th><th scope="col" className="num">Difference</th><th scope="col">Note</th></tr></thead>
            <tbody>
              {shifts.map((shift) => (
                <tr key={shift.id}>
                  <td data-label="Cashier">{shift.user_name}</td>
                  <td data-label="Opened" className="nowrap">{formatDateTime(shift.opened_at)}</td>
                  <td data-label="Closed" className="nowrap">{shift.closed_at ? formatDateTime(shift.closed_at) : <span className="badge is-success">Open</span>}</td>
                  <td data-label="Bills" className="num">{shift.bills}</td>
                  <td data-label="Cash expected" className="num">{formatMoney(shift.expected_cash)}</td>
                  <td data-label="Counted" className="num">{shift.counted_cash === null ? '—' : formatMoney(shift.counted_cash)}</td>
                  <td data-label="Difference" className="num">{shift.difference === null ? '—' : shift.difference === 0 ? 'Matches' : <span className={shift.difference < 0 ? 'is-loss' : ''}>{shift.difference < 0 ? '−' : '+'}{formatMoney(Math.abs(shift.difference))}</span>}</td>
                  <td data-label="Note">{shift.note || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
