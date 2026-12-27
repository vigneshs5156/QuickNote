import { useState } from 'react';
import Dialog from './ui/Dialog';
import { formatDateTime, formatMoney, paymentLabel, toPaise, toRupeeText } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const KIND = { sale: 'Bought on credit', payment: 'Paid', refund: 'Refund to khata', adjustment: 'Adjustment' };

/** Take a khata payment from a customer. Cash taken counts in the cashier's drawer shift. */
export function CollectDialog({ customer, onClose, onCollected }) {
  return (
    <Dialog open={Boolean(customer)} title={customer ? `Collect khata payment · ${customer.name || customer.phone}` : 'Collect payment'} onClose={onClose}>
      {customer && <CollectForm customer={customer} onCancel={onClose} onCollected={onCollected} />}
    </Dialog>
  );
}

function CollectForm({ customer, onCancel, onCollected }) {
  const [amount, setAmount] = useState(toRupeeText(customer.balance));
  const [method, setMethod] = useState('cash');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const paise = toPaise(amount);

  async function submit(event) {
    event.preventDefault();
    if (!paise) { setError('Enter the amount in rupees.'); return; }
    if (paise > customer.balance) { setError(`They owe ${formatMoney(customer.balance)}; take at most that.`); return; }
    setBusy(true);
    try {
      onCollected(await api.collectPayment(customer.id, { amount: paise, method, note: note.trim() }));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="payment-form" onSubmit={submit}>
      <p className="payment-total"><span>Owes</span><strong>{formatMoney(customer.balance)}</strong></p>
      <label className="field"><span>Amount paid now (₹)</span><input autoFocus data-autofocus inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <div className="segmented payment-methods" role="group" aria-label="Paid by">
        {['cash', 'upi', 'card'].map((option) => (
          <button key={option} type="button" aria-pressed={method === option} onClick={() => setMethod(option)}>{paymentLabel[option]}</button>
        ))}
      </div>
      <label className="field"><span>Note (optional)</span><input maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      {paise > 0 && paise <= customer.balance && <p className="change-due"><span>Still owed after this</span><strong>{formatMoney(customer.balance - paise)}</strong></p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !paise}>{busy ? 'Saving…' : `Take ${paise ? formatMoney(paise) : 'payment'}`}</button>
      </div>
    </form>
  );
}

/** Every change to what a customer owes. */
export function LedgerDialog({ customer, onClose }) {
  return (
    <Dialog open={Boolean(customer)} title={customer ? `Khata · ${customer.name || customer.phone}` : 'Khata'} onClose={onClose} wide>
      {customer && <Ledger customer={customer} />}
    </Dialog>
  );
}

function Ledger({ customer }) {
  const { data, error, loading } = useApi(() => api.customerLedger(customer.id), [customer.id]);
  return (
    <>
      <p className="bill-owner-line">Owes {formatMoney(customer.balance)}{customer.credit_limit !== null ? ` · limit ${formatMoney(customer.credit_limit)}` : ' · no credit allowed'}</p>
      {error && <p className="form-message is-error" role="alert">{error.message}</p>}
      {data?.length ? (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th scope="col">When</th><th scope="col">What</th><th scope="col">By</th><th scope="col" className="num">Amount</th><th scope="col" className="num">Owes after</th></tr></thead>
            <tbody>
              {data.map((entry) => (
                <tr key={entry.id}>
                  <td className="nowrap">{formatDateTime(entry.created_at)}</td>
                  <td>
                    {KIND[entry.kind]}{entry.bill_number ? ` · bill #${entry.bill_number}` : ''}{entry.method ? ` · ${paymentLabel[entry.method] || entry.method}` : ''}
                    {entry.note && <small className="line-meta">{entry.note}</small>}
                  </td>
                  <td>{entry.user_name}</td>
                  <td className="num">{entry.amount > 0 ? '+' : '−'}{formatMoney(Math.abs(entry.amount))}</td>
                  <td className="num">{formatMoney(entry.balance_after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="admin-empty">{loading ? 'Loading…' : 'Nothing on this khata yet.'}</p>}
    </>
  );
}
