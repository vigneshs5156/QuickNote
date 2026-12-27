import { Fragment, useCallback, useEffect, useState } from 'react';
import Dialog from './ui/Dialog';
import Icon from './Icon';
import { PrintArea } from './Receipt';
import { useApp } from '../lib/appContext';
import { formatDateTime, formatMoney, formatTime, toPaise, toRupeeText } from '../lib/format';
import { api } from '../services/api';

const NOTES = [50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100]; // ₹500 … ₹1 (paise)

/** The cashier's drawer at the billing counter: open a shift with the float, close it by counting the cash.
 * onDialogChange tells the billing screen when a dialog is open, so it doesn't pull keystrokes to the search box. */
export default function ShiftPanel({ onDialogChange, refreshKey }) {
  const [shift, setShift] = useState(undefined); // undefined = loading, null = none open
  const [dialog, setDialog] = useState(null); // null | 'open' | 'close' | { closed shift }
  const load = useCallback(() => api.currentShift().then(setShift).catch(() => setShift(null)), []);
  useEffect(() => { load(); }, [load, refreshKey]);
  useEffect(() => { onDialogChange?.(Boolean(dialog)); }, [dialog, onDialogChange]);

  if (shift === undefined) return null;
  return (
    <div className="shift-panel">
      {shift ? (
        <>
          <span><strong>Shift open</strong> since {formatTime(shift.opened_at)} · drawer should have {formatMoney(shift.expected_cash)}</span>
          <button type="button" className="text-button" onClick={() => setDialog('close')}>Close shift</button>
        </>
      ) : (
        <>
          <span>No shift open</span>
          <button type="button" className="text-button" onClick={() => setDialog('open')}>Open shift</button>
        </>
      )}
      {/* A native dialog's close event arrives after the next one may have opened: each clears only itself. */}
      <Dialog open={dialog === 'open'} title="Open shift" onClose={() => setDialog((d) => (d === 'open' ? null : d))}>
        {dialog === 'open' && <OpenForm onCancel={() => setDialog(null)} onOpened={(opened) => { setShift(opened); setDialog(null); }} />}
      </Dialog>
      <Dialog open={dialog === 'close'} title="Close shift" onClose={() => setDialog((d) => (d === 'close' ? null : d))} wide>
        {dialog === 'close' && shift && <CloseForm shift={shift} onCancel={() => setDialog(null)} onClosed={(closed) => { setShift(null); setDialog(closed); }} />}
      </Dialog>
      <Dialog open={Boolean(dialog?.id)} title="Shift closed" onClose={() => setDialog((d) => (d?.id ? null : d))}
        footer={dialog?.id && (
          <>
            <span className="dialog-spacer" />
            <button type="button" className="secondary-button" onClick={() => window.print()}><Icon name="print" size={16} /> Print</button>
            <button type="button" className="primary-button" onClick={() => setDialog(null)}>Done</button>
          </>
        )}>
        {dialog?.id && <ClosedSummary shift={dialog} />}
      </Dialog>
    </div>
  );
}

function OpenForm({ onCancel, onOpened }) {
  const [cash, setCash] = useState('');
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const paise = cash === '' ? 0 : toPaise(cash);
    if (paise === null) { setError('Enter the cash in rupees, e.g. 1000.'); return; }
    try {
      onOpened(await api.openShift(paise));
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <form className="form-grid" onSubmit={submit}>
      <label className="field span-2"><span>Cash in the drawer now (₹)</span><input autoFocus data-autofocus inputMode="decimal" value={cash} onChange={(event) => setCash(event.target.value)} placeholder="0" /></label>
      <p className="hint span-2">At the end, count the drawer and close the shift. The owner sees any difference.</p>
      {error && <p className="form-message is-error span-2" role="alert">{error}</p>}
      <div className="dialog-footer is-inline span-2">
        <span className="dialog-spacer" />
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button">Open shift</button>
      </div>
    </form>
  );
}

function CloseForm({ shift, onCancel, onClosed }) {
  const [counts, setCounts] = useState({});
  const [coins, setCoins] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const coinPaise = coins === '' ? 0 : toPaise(coins);
  const counted = NOTES.reduce((sum, value) => sum + value * (Number(counts[value]) || 0), 0) + (coinPaise || 0);
  const difference = counted - shift.expected_cash;

  async function submit(event) {
    event.preventDefault();
    if (coinPaise === null) { setError('Enter coins in rupees, e.g. 37.50.'); return; }
    if (difference !== 0 && !note.trim() && !window.confirm(`The drawer is ${formatMoney(Math.abs(difference))} ${difference < 0 ? 'short' : 'over'}. Close the shift anyway?`)) return;
    setBusy(true);
    try {
      onClosed(await api.closeShift(shift.id, counted, note.trim()));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="form-grid" onSubmit={submit}>
      <ShiftFigures shift={shift} />
      <div className="span-2">
        <p className="field-label">Count the drawer</p>
        <div className="denominations">
          {NOTES.map((value) => (
            <label key={value} className="denomination">
              <span>₹{value / 100} ×</span>
              <input inputMode="numeric" value={counts[value] || ''} placeholder="0" aria-label={`Number of ₹${value / 100}`}
                onChange={(event) => setCounts({ ...counts, [value]: event.target.value.replace(/\D/g, '') })} />
            </label>
          ))}
          <label className="denomination"><span>Coins ₹</span><input inputMode="decimal" value={coins} placeholder="0" aria-label="Coins in rupees" onChange={(event) => setCoins(event.target.value)} /></label>
        </div>
      </div>
      <p className={`change-due span-2 ${difference === 0 ? '' : 'is-short'}`}>
        <span>Counted {formatMoney(counted)} · expected {formatMoney(shift.expected_cash)}</span>
        <strong>{difference === 0 ? 'Matches' : `${difference < 0 ? 'Short' : 'Over'} ${formatMoney(Math.abs(difference))}`}</strong>
      </p>
      <label className="field span-2"><span>Note (why it doesn't match, cash taken out…)</span><input maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      {error && <p className="form-message is-error span-2" role="alert">{error}</p>}
      <div className="dialog-footer is-inline span-2">
        <span className="dialog-spacer" />
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Closing…' : `Close shift · ${formatMoney(counted)}`}</button>
      </div>
    </form>
  );
}

function ShiftFigures({ shift }) {
  return (
    <dl className="shift-figures span-2">
      <dt>Opened</dt><dd>{formatDateTime(shift.opened_at)} by {shift.user_name}</dd>
      <dt>Bills</dt><dd>{shift.bills}</dd>
      <dt>Opening cash</dt><dd>{formatMoney(shift.opening_cash)}</dd>
      <dt>Cash sales</dt><dd>+{formatMoney(shift.cash_sales)}</dd>
      {shift.cash_collections > 0 && <><dt>Khata payments (cash)</dt><dd>+{formatMoney(shift.cash_collections)}</dd></>}
      {shift.cash_refunds > 0 && <><dt>Cash refunds</dt><dd>−{formatMoney(shift.cash_refunds)}</dd></>}
      <dt><strong>Cash expected</strong></dt><dd><strong>{formatMoney(shift.expected_cash)}</strong></dd>
      <dt>UPI</dt><dd>{formatMoney(shift.upi_sales)}</dd>
      <dt>Card</dt><dd>{formatMoney(shift.card_sales)}</dd>
    </dl>
  );
}

function ClosedSummary({ shift }) {
  const { settings } = useApp();
  return (
    <>
      <ShiftFigures shift={shift} />
      <p className={`change-due ${shift.difference === 0 ? '' : 'is-short'}`}>
        <span>Counted {formatMoney(shift.counted_cash)}</span>
        <strong>{shift.difference === 0 ? 'Matches' : `${shift.difference < 0 ? 'Short' : 'Over'} ${formatMoney(Math.abs(shift.difference))}`}</strong>
      </p>
      <PrintArea><ShiftReceipt shift={shift} store={settings} /></PrintArea>
    </>
  );
}

/** 80 mm shift report (a "Z report") to keep with the cash. */
export function ShiftReceipt({ shift, store }) {
  const rows = [
    ['Opened', formatDateTime(shift.opened_at)], ['Closed', shift.closed_at ? formatDateTime(shift.closed_at) : '—'],
    ['Cashier', shift.user_name], ['Bills', String(shift.bills)], ['Opening cash', toRupeeText(shift.opening_cash)],
    ['Cash sales', toRupeeText(shift.cash_sales)], ['Khata collected', toRupeeText(shift.cash_collections)], ['Cash refunds', toRupeeText(shift.cash_refunds)],
    ['Cash expected', toRupeeText(shift.expected_cash)], ['Cash counted', toRupeeText(shift.counted_cash)],
    ['Difference', toRupeeText(shift.difference)], ['UPI', toRupeeText(shift.upi_sales)], ['Card', toRupeeText(shift.card_sales)],
  ];
  return (
    <div className="receipt">
      <header className="receipt-store"><strong>{store.name}</strong><p className="receipt-title">SHIFT REPORT</p></header>
      <dl className="receipt-meta">{rows.map(([label, value]) => <Fragment key={label}><dt>{label}</dt><dd>{value}</dd></Fragment>)}</dl>
      {shift.note && <p className="receipt-footer">{shift.note}</p>}
      <p className="receipt-footer">Signature: ____________</p>
    </div>
  );
}
