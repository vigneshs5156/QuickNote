import { useEffect, useState } from 'react';
import { api } from '../services/api';
import Dialog from './ui/Dialog';
import { formatMoney, paymentLabel, toPaise, toRupeeText } from '../lib/format';
import { isValidGstin } from '../lib/gst';

const METHODS = ['cash', 'upi', 'card', 'credit', 'split'];

/** Quick cash amounts: exact, then the next round notes above the total. */
function cashSuggestions(total) {
  const options = new Set([total]);
  for (const step of [5000, 10000, 50000, 200000]) {
    const rounded = Math.ceil(total / step) * step;
    if (rounded > total) options.add(rounded);
  }
  return [...options].sort((a, b) => a - b).slice(0, 4);
}

/** customer: the bill's { phone, name }, if any. With one, part or all of the bill can go on their khata. */
export default function PaymentDialog({ open, total, error, customer, onClose, onConfirm }) {
  return (
    <Dialog open={open} title="Take payment" onClose={onClose}>
      {open && <PaymentForm total={total} error={error} phone={customer?.phone || ''} onCancel={onClose} onConfirm={onConfirm} />}
    </Dialog>
  );
}

function PaymentForm({ total, error, phone, onCancel, onConfirm }) {
  // The customer's khata, looked up by phone: { balance, credit_limit } or null (new customer / none).
  const [khata, setKhata] = useState(null);
  useEffect(() => {
    if (!phone) return;
    api.customers(phone).then((found) => setKhata(found.find((c) => c.phone === phone) || null)).catch(() => {});
  }, [phone]);
  const available = khata && khata.credit_limit !== null ? Math.max(0, khata.credit_limit - khata.balance) : 0;
  const splitKeys = phone ? ['cash', 'upi', 'card', 'credit'] : ['cash', 'upi', 'card'];
  const [method, setMethod] = useState('cash');
  const [received, setReceived] = useState('');
  const [reference, setReference] = useState('');
  const [split, setSplit] = useState({ cash: '', upi: '', card: '', credit: '' });
  const [busy, setBusy] = useState(false);
  // A registered business buying: their GSTIN and name go on a B2B tax invoice.
  const [buyer, setBuyer] = useState({ open: false, gstin: '', name: '' });

  const receivedPaise = received === '' ? total : toPaise(received);
  const change = receivedPaise !== null ? receivedPaise - total : null;
  const splitPaise = Object.fromEntries(Object.entries(split).filter(([key]) => splitKeys.includes(key)).map(([key, value]) => [key, value === '' ? 0 : toPaise(value)]));
  const splitValid = Object.values(splitPaise).every((value) => value !== null);
  const splitPaid = splitValid ? Object.values(splitPaise).reduce((sum, value) => sum + value, 0) : 0;
  const splitLeft = total - splitPaid;

  let problem = null;
  if (method === 'cash' && (receivedPaise === null || change < 0)) problem = 'Cash received must cover the bill.';
  if (method === 'split' && (!splitValid || splitLeft !== 0)) problem = splitLeft > 0 ? `${formatMoney(splitLeft)} still to pay.` : splitLeft < 0 ? `${formatMoney(-splitLeft)} too much.` : 'Enter amounts in rupees.';
  const onKhata = method === 'credit' ? total : method === 'split' ? (splitPaise.credit || 0) : 0;
  if (onKhata > 0) {
    if (!khata || khata.credit_limit === null) problem = 'This customer isn\'t allowed credit. A manager can set a credit limit on the Customers page.';
    else if (onKhata > available) problem = `Over the credit limit: ${formatMoney(available)} available on this khata.`;
  }
  const buyerProblem = buyer.open && buyer.gstin
    ? (!isValidGstin(buyer.gstin) ? 'That GSTIN is not valid. Check it for typing mistakes.' : !buyer.name.trim() ? 'Enter the business name.' : null)
    : null;

  async function submit(event) {
    event.preventDefault();
    if (problem || buyerProblem || busy) return;
    let payments;
    let cashTendered;
    if (method === 'split') {
      payments = Object.entries(splitPaise).filter(([, amount]) => amount > 0).map(([key, amount]) => ({ method: key, amount }));
    } else {
      payments = [{ method, amount: total, reference: method === 'upi' || method === 'card' ? reference.trim() : '' }];
      if (method === 'cash') cashTendered = receivedPaise;
    }
    setBusy(true);
    try {
      const business = buyer.open && buyer.gstin ? { gstin: buyer.gstin.trim().toUpperCase(), name: buyer.name.trim() } : null;
      await onConfirm({ payments, cashTendered, buyer: business });
    } catch {
      // The error is shown from the parent's error prop.
    } finally {
      setBusy(false);
    }
  }

  function fillRemaining(key) {
    const others = Object.entries(splitPaise).filter(([other]) => other !== key).reduce((sum, [, value]) => sum + (value || 0), 0);
    setSplit({ ...split, [key]: toRupeeText(Math.max(0, total - others)) });
  }

  return (
    <form className="payment-form" onSubmit={submit}>
      <p className="payment-total"><span>Amount due</span><strong>{formatMoney(total)}</strong></p>
      <div className="segmented payment-methods" role="group" aria-label="Payment method">
        {METHODS.filter((option) => option !== 'credit' || phone).map((option) => (
          <button key={option} type="button" aria-pressed={method === option} onClick={() => setMethod(option)}>
            {option === 'split' ? 'Split' : paymentLabel[option]}
          </button>
        ))}
      </div>
      {phone && (method === 'credit' || (method === 'split' && splitPaise.credit > 0)) && (
        <p className="hint">
          {khata && khata.credit_limit !== null
            ? `Khata: owes ${formatMoney(khata.balance)} · limit ${formatMoney(khata.credit_limit)} · ${formatMoney(available)} available.`
            : 'No khata for this customer yet.'}
        </p>
      )}

      {method === 'cash' && (
        <>
          <label className="field">
            <span>Cash received</span>
            <input autoFocus data-autofocus inputMode="decimal" value={received} placeholder={toRupeeText(total)} onChange={(event) => setReceived(event.target.value)} />
          </label>
          <div className="quick-cash">
            {cashSuggestions(total).map((amount) => (
              <button key={amount} type="button" className="secondary-button" onClick={() => setReceived(toRupeeText(amount))}>
                {amount === total ? 'Exact' : formatMoney(amount)}
              </button>
            ))}
          </div>
          <p className={`change-due ${change !== null && change >= 0 ? '' : 'is-short'}`}>
            <span>Change to give</span><strong>{change !== null && change >= 0 ? formatMoney(change) : '—'}</strong>
          </p>
        </>
      )}

      {(method === 'upi' || method === 'card') && (
        <label className="field">
          <span>{method === 'upi' ? 'UPI reference / UTR (optional)' : 'Card slip / last 4 digits (optional)'}</span>
          <input autoFocus value={reference} maxLength={80} onChange={(event) => setReference(event.target.value)} />
        </label>
      )}

      {method === 'split' && (
        <div className="split-grid">
          {splitKeys.map((key, index) => (
            <div key={key} className="field">
              <span>{paymentLabel[key]}</span>
              <div className="split-row">
                <input autoFocus={index === 0} inputMode="decimal" value={split[key]} placeholder="0.00" aria-label={`${paymentLabel[key]} amount`}
                  onChange={(event) => setSplit({ ...split, [key]: event.target.value })} />
                <button type="button" className="text-button" onClick={() => fillRemaining(key)}>Rest</button>
              </div>
            </div>
          ))}
          <p className={`change-due ${splitLeft === 0 ? '' : 'is-short'}`}><span>Still to pay</span><strong>{formatMoney(Math.max(0, splitLeft))}</strong></p>
        </div>
      )}

      <details className="buyer-fields" open={buyer.open} onToggle={(event) => setBuyer({ ...buyer, open: event.currentTarget.open })}>
        <summary>Business customer? Add their GSTIN for a B2B tax invoice</summary>
        <div className="form-grid">
          <label className="field"><span>Buyer GSTIN</span>
            <input value={buyer.gstin} maxLength={15} placeholder="e.g. 33ABCDE1234F1Z5" autoCapitalize="characters"
              onChange={(event) => setBuyer({ ...buyer, gstin: event.target.value.toUpperCase().replace(/\s/g, '') })} />
          </label>
          <label className="field"><span>Business name</span>
            <input value={buyer.name} maxLength={120} onChange={(event) => setBuyer({ ...buyer, name: event.target.value })} />
          </label>
        </div>
        {buyerProblem && <p className="form-message is-error" role="status">{buyerProblem}</p>}
      </details>

      {(problem && (method !== 'cash' || received !== '')) && <p className="form-message is-error" role="status">{problem}</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Back to bill</button>
        <button type="submit" className="primary-button" disabled={Boolean(problem) || Boolean(buyerProblem) || busy}>{busy ? 'Saving…' : `Complete sale · ${formatMoney(total)}`}</button>
      </div>
    </form>
  );
}
