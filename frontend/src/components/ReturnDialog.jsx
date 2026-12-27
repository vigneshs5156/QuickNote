import { useState } from 'react';
import Dialog from './ui/Dialog';
import { formatMoney, formatQuantity, paymentLabel } from '../lib/format';
import { api } from '../services/api';

const WHOLE = new Set(['pcs', 'pack']);
const REASONS = ['Damaged or expired', 'Wrong item', 'Customer changed mind', 'Billed by mistake'];

/** Take items back against a paid bill. The server works out the refund; this shows an estimate. */
export default function ReturnDialog({ bill, open, onClose, onReturned }) {
  return (
    <Dialog open={open} title={bill ? `Return items · ${bill.invoice_no || `Bill #${bill.number}`}` : 'Return items'} onClose={onClose} wide>
      {open && bill && <ReturnForm bill={bill} onCancel={onClose} onReturned={onReturned} />}
    </Dialog>
  );
}

function ReturnForm({ bill, onCancel, onReturned }) {
  const lines = bill.items.filter((item) => item.id && item.quantity - (item.returned_quantity || 0) > 1e-9);
  const [quantities, setQuantities] = useState({});
  const [reason, setReason] = useState('');
  const [method, setMethod] = useState(bill.payments[0]?.method || 'cash');
  const [restock, setRestock] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const chosen = lines
    .map((item) => ({ item, quantity: Number(quantities[item.id] || 0) }))
    .filter(({ quantity }) => quantity > 0);
  const estimate = chosen.reduce((sum, { item, quantity }) => sum + Math.round(((item.line_total - item.discount_share) * quantity) / item.quantity), 0);

  function setQuantity(item, value) {
    setQuantities({ ...quantities, [item.id]: value.replace(/[^\d.]/g, '') });
  }

  async function submit(event) {
    event.preventDefault();
    setError('');
    for (const { item, quantity } of chosen) {
      const left = item.quantity - (item.returned_quantity || 0);
      if (quantity > left + 1e-9) { setError(`Only ${formatQuantity(left, item.unit)} of ${item.name} can be returned.`); return; }
      if (WHOLE.has(item.unit) && !Number.isInteger(quantity)) { setError(`${item.name} is sold by the ${item.unit}; use a whole number.`); return; }
    }
    if (!chosen.length) { setError('Enter how many of each item came back.'); return; }
    if (reason.trim().length < 3) { setError('Say why the items came back.'); return; }
    setBusy(true);
    try {
      const note = await api.returnItems(bill.id, {
        items: chosen.map(({ item, quantity }) => ({ bill_item_id: item.id, quantity })),
        reason: reason.trim(), refund_method: method, restock,
      });
      onReturned(note);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  if (!lines.length) {
    return <p className="admin-empty">Everything on this bill has already been returned.</p>;
  }

  return (
    <form className="form-grid" onSubmit={submit}>
      <div className="table-scroll span-2">
        <table className="data-table">
          <thead><tr><th scope="col">Item</th><th scope="col" className="num">Sold</th><th scope="col" className="num">Returned</th><th scope="col" className="num">Paid</th><th scope="col">Return now</th></tr></thead>
          <tbody>
            {lines.map((item) => {
              const left = item.quantity - (item.returned_quantity || 0);
              return (
                <tr key={item.id}>
                  <td>{item.name}</td>
                  <td className="num">{formatQuantity(item.quantity, item.unit)}</td>
                  <td className="num">{item.returned_quantity ? formatQuantity(item.returned_quantity, item.unit) : '—'}</td>
                  <td className="num">{formatMoney(item.line_total - item.discount_share)}</td>
                  <td>
                    <div className="return-qty">
                      <input inputMode="decimal" aria-label={`Quantity of ${item.name} to return`} value={quantities[item.id] || ''} placeholder="0"
                        onChange={(event) => setQuantity(item, event.target.value)} />
                      <button type="button" className="text-button" onClick={() => setQuantity(item, String(+left.toFixed(3)))}>All {formatQuantity(+left.toFixed(3), item.unit)}</button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <label className="field span-2">
        <span>Reason</span>
        <input list="return-reasons" required minLength={3} maxLength={300} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="e.g. Damaged pack" />
        <datalist id="return-reasons">{REASONS.map((text) => <option key={text} value={text} />)}</datalist>
      </label>
      <div className="field">
        <span>Pay back by</span>
        <div className="segmented" role="group" aria-label="Refund method">
          {(bill.customer_phone ? ['cash', 'upi', 'card', 'credit'] : ['cash', 'upi', 'card']).map((option) => (
            <button key={option} type="button" aria-pressed={method === option} onClick={() => setMethod(option)}>{paymentLabel[option]}</button>
          ))}
        </div>
      </div>
      <label className="switch"><input type="checkbox" checked={restock} onChange={(event) => setRestock(event.target.checked)} /><span>Put the items back in stock (untick for damaged goods)</span></label>
      <p className="payment-total span-2"><span>Refund (about)</span><strong>{formatMoney(estimate)}</strong></p>
      {error && <p className="form-message is-error span-2" role="alert">{error}</p>}
      <div className="dialog-footer is-inline span-2">
        <span className="dialog-spacer" />
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !chosen.length}>{busy ? 'Saving…' : 'Make credit note & refund'}</button>
      </div>
    </form>
  );
}
