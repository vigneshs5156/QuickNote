import { useState } from 'react';
import Dialog from './ui/Dialog';
import { formatMoney, paymentLabel, toPaise, toRupeeText } from '../lib/format';

const METHODS = ['cash', 'upi', 'card', 'split'];

/** Quick cash amounts: exact, then the next round notes above the total. */
function cashSuggestions(total) {
  const options = new Set([total]);
  for (const step of [5000, 10000, 50000, 200000]) {
    const rounded = Math.ceil(total / step) * step;
    if (rounded > total) options.add(rounded);
  }
  return [...options].sort((a, b) => a - b).slice(0, 4);
}

export default function PaymentDialog({ open, total, error, onClose, onConfirm }) {
  return (
    <Dialog open={open} title="Take payment" onClose={onClose}>
      {open && <PaymentForm total={total} error={error} onCancel={onClose} onConfirm={onConfirm} />}
    </Dialog>
  );
}

function PaymentForm({ total, error, onCancel, onConfirm }) {
  const [method, setMethod] = useState('cash');
  const [received, setReceived] = useState('');
  const [reference, setReference] = useState('');
  const [split, setSplit] = useState({ cash: '', upi: '', card: '' });
  const [busy, setBusy] = useState(false);

  const receivedPaise = received === '' ? total : toPaise(received);
  const change = receivedPaise !== null ? receivedPaise - total : null;
  const splitPaise = Object.fromEntries(Object.entries(split).map(([key, value]) => [key, value === '' ? 0 : toPaise(value)]));
  const splitValid = Object.values(splitPaise).every((value) => value !== null);
  const splitPaid = splitValid ? Object.values(splitPaise).reduce((sum, value) => sum + value, 0) : 0;
  const splitLeft = total - splitPaid;

  let problem = null;
  if (method === 'cash' && (receivedPaise === null || change < 0)) problem = 'Cash received must cover the bill.';
  if (method === 'split' && (!splitValid || splitLeft !== 0)) problem = splitLeft > 0 ? `${formatMoney(splitLeft)} still to pay.` : splitLeft < 0 ? `${formatMoney(-splitLeft)} too much.` : 'Enter amounts in rupees.';

  async function submit(event) {
    event.preventDefault();
    if (problem || busy) return;
    let payments;
    let cashTendered;
    if (method === 'split') {
      payments = Object.entries(splitPaise).filter(([, amount]) => amount > 0).map(([key, amount]) => ({ method: key, amount }));
    } else {
      payments = [{ method, amount: total, reference: method === 'cash' ? '' : reference.trim() }];
      if (method === 'cash') cashTendered = receivedPaise;
    }
    setBusy(true);
    try {
      await onConfirm({ payments, cashTendered });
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
        {METHODS.map((option) => (
          <button key={option} type="button" aria-pressed={method === option} onClick={() => setMethod(option)}>
            {option === 'split' ? 'Split' : paymentLabel[option]}
          </button>
        ))}
      </div>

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
          {['cash', 'upi', 'card'].map((key, index) => (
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

      {(problem && (method !== 'cash' || received !== '')) && <p className="form-message is-error" role="status">{problem}</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Back to bill</button>
        <button type="submit" className="primary-button" disabled={Boolean(problem) || busy}>{busy ? 'Saving…' : `Complete sale · ${formatMoney(total)}`}</button>
      </div>
    </form>
  );
}
