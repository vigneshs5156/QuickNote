import { useState } from 'react';
import Dialog from './ui/Dialog';
import Icon from './Icon';
import Receipt, { PrintArea } from './Receipt';
import { hasRole, useApp } from '../lib/appContext';
import { formatMoney } from '../lib/format';
import { api } from '../services/api';

/** A bill's receipt with Print, and Cancel bill for managers. */
export default function BillDialog({ bill, onClose, onChanged, primaryAction }) {
  const { user, settings } = useApp();
  const [voiding, setVoiding] = useState(false);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const canVoid = bill && bill.status === 'paid' && hasRole(user, 'manager');

  async function confirmVoid(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const updated = await api.voidBill(bill.id, reason);
      setVoiding(false);
      setReason('');
      onChanged?.(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function close() {
    setVoiding(false);
    setReason('');
    setError('');
    onClose();
  }

  return (
    <Dialog open={Boolean(bill)} title={bill ? `Bill #${bill.id}` : 'Bill'} onClose={close}
      footer={bill && !voiding && (
        <>
          {canVoid && <button type="button" className="secondary-button danger-text" onClick={() => setVoiding(true)}>Cancel bill</button>}
          <span className="dialog-spacer" />
          <button type="button" className="secondary-button" onClick={() => window.print()}><Icon name="print" size={16} /> Print</button>
          {primaryAction || <button type="button" className="primary-button" onClick={close}>Done</button>}
        </>
      )}>
      {bill && (
        <>
          {voiding ? (
            <form className="void-form" onSubmit={confirmVoid}>
              <p>
                Cancel bill #{bill.id} for <strong>{formatMoney(bill.total)}</strong>? Its stock goes back on the shelf and it
                drops out of sales. This can't be undone.
              </p>
              <label className="field">
                <span>Reason (required)</span>
                <input required minLength={3} autoFocus value={reason} onChange={(event) => setReason(event.target.value)} placeholder="e.g. Customer changed mind" />
              </label>
              {error && <p className="form-message is-error" role="alert">{error}</p>}
              <div className="dialog-footer is-inline">
                <button type="button" className="secondary-button" onClick={() => setVoiding(false)}>Keep bill</button>
                <button type="submit" className="primary-button danger-button" disabled={busy || reason.trim().length < 3}>{busy ? 'Cancelling…' : 'Cancel bill'}</button>
              </div>
            </form>
          ) : (
            <>
              {bill.status === 'void' && (
                <p className="admin-alert is-error">This bill was cancelled by {bill.voided_by_name}: {bill.void_reason}</p>
              )}
              {bill.profit !== null && bill.profit !== undefined && (
                <p className="bill-owner-line">Cost {formatMoney(bill.cost_total)} · Profit {formatMoney(bill.profit)}{bill.cost_missing && ' (some items have no cost)'}</p>
              )}
              <div className="receipt-preview"><Receipt bill={bill} store={settings} /></div>
            </>
          )}
          <PrintArea><Receipt bill={bill} store={settings} /></PrintArea>
        </>
      )}
    </Dialog>
  );
}
