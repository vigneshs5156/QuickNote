import { useState } from 'react';
import Dialog from './ui/Dialog';
import Icon from './Icon';
import Receipt, { CreditNoteReceipt, PrintArea } from './Receipt';
import ReturnDialog from './ReturnDialog';
import { hasRole, useApp } from '../lib/appContext';
import { formatDateTime, formatMoney, formatQuantity, paymentLabel } from '../lib/format';
import { api } from '../services/api';

/** A bill's receipt with Print, WhatsApp and (for managers) returns. Bills are final once paid: items come back
 * on a credit note instead. onChanged runs after a return, so lists can refresh. */
export default function BillDialog({ bill, onClose, primaryAction, onChanged }) {
  // Keep the bill fresh after a return without making every caller reload it.
  const [state, setState] = useState({ source: bill, current: bill });
  if (state.source !== bill) setState({ source: bill, current: bill });
  const current = state.current;
  return <BillView key={current?.id ?? 'none'} bill={current} onClose={onClose} primaryAction={primaryAction}
    onChanged={(next) => { setState((s) => ({ ...s, current: next })); onChanged?.(next); }} />;
}

function BillView({ bill, onClose, primaryAction, onChanged }) {
  const { settings, user } = useApp();
  const [returning, setReturning] = useState(false);
  const [note, setNote] = useState(null); // a credit note being shown
  const [error, setError] = useState('');
  const canReturn = hasRole(user, 'manager') && bill?.status === 'paid' && (bill.refunded || 0) < bill.total;

  async function openNote(id) {
    setError('');
    try {
      setNote(await api.creditNote(id));
    } catch (err) {
      setError(err.message);
    }
  }

  async function returned(created) {
    setReturning(false);
    setNote(created);
    try {
      onChanged(await api.bill(bill.id));
    } catch {
      // The credit note is saved; the bill refreshes next time it opens.
    }
  }

  return (
    <>
      <Dialog open={Boolean(bill)} title={bill ? `Bill #${bill.number}${bill.invoice_no ? ` · ${bill.invoice_no}` : ''}` : 'Bill'} onClose={onClose}
        footer={bill && (
          <>
            {canReturn && <button type="button" className="secondary-button" onClick={() => setReturning(true)}><Icon name="refresh" size={16} /> Return items</button>}
            <span className="dialog-spacer" />
            {bill.customer_phone && (
              <a className="secondary-button" href={whatsappLink(bill, settings)} target="_blank" rel="noopener noreferrer"><Icon name="send" size={16} /> WhatsApp</a>
            )}
            <button type="button" className="secondary-button" onClick={() => window.print()}><Icon name="print" size={16} /> Print</button>
            {primaryAction || <button type="button" className="primary-button" onClick={onClose}>Done</button>}
          </>
        )}>
        {bill && (
          <>
            {bill.status === 'void' && (
              <p className="admin-alert is-error">This bill was cancelled by {bill.voided_by_name}: {bill.void_reason}</p>
            )}
            {bill.profit !== null && bill.profit !== undefined && (
              <p className="bill-owner-line">Cost {formatMoney(bill.cost_total)} · Profit {formatMoney(bill.profit)}{bill.cost_missing && ' (some items have no cost)'}</p>
            )}
            {bill.credit_notes?.length > 0 && (
              <div className="bill-returns">
                <strong>{bill.refunded >= bill.total ? 'Fully returned' : 'Partly returned'} · {formatMoney(bill.refunded)} refunded</strong>
                <ul>
                  {bill.credit_notes.map((entry) => (
                    <li key={entry.id}>
                      {hasRole(user, 'manager')
                        ? <button type="button" className="link-button" onClick={() => openNote(entry.id)}>{entry.note_no}</button>
                        : entry.note_no}
                      {' '}· {formatDateTime(entry.created_at)} · {formatMoney(entry.total)} by {paymentLabel[entry.refund_method]}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {error && <p className="form-message is-error" role="alert">{error}</p>}
            <div className="receipt-preview"><Receipt bill={bill} store={settings} /></div>
            {!note && <PrintArea><Receipt bill={bill} store={settings} /></PrintArea>}
          </>
        )}
      </Dialog>
      <ReturnDialog bill={bill} open={returning} onClose={() => setReturning(false)} onReturned={returned} />
      <Dialog open={Boolean(note)} title={note ? `Credit note ${note.note_no}` : 'Credit note'} onClose={() => setNote(null)}
        footer={note && (
          <>
            <span className="dialog-spacer" />
            <button type="button" className="secondary-button" onClick={() => window.print()}><Icon name="print" size={16} /> Print</button>
            <button type="button" className="primary-button" onClick={() => setNote(null)}>Back to bill</button>
          </>
        )}>
        {note && (
          <>
            <p className="bill-owner-line">Refund {formatMoney(note.total)} by {paymentLabel[note.refund_method]}. {note.items.every((i) => i.restocked) ? 'Items are back in stock.' : 'Items were not put back in stock.'}</p>
            <div className="receipt-preview"><CreditNoteReceipt note={note} store={settings} /></div>
            <PrintArea><CreditNoteReceipt note={note} store={settings} /></PrintArea>
          </>
        )}
      </Dialog>
    </>
  );
}

/** A wa.me link with the bill as a message, to the customer's phone (Indian numbers get +91). */
function whatsappLink(bill, store) {
  const digits = bill.customer_phone.replace(/\D/g, '');
  const phone = digits.length === 10 ? `91${digits}` : digits;
  const lines = [
    `*${store.name}*`,
    `Invoice ${bill.invoice_no || `#${bill.number}`} · ${formatDateTime(bill.created_at)}`,
    '',
    ...bill.items.map((item) => `${formatQuantity(item.quantity, item.unit)} × ${item.name} — ${formatMoney(item.line_total)}`),
    '',
  ];
  if (bill.discount) lines.push(`Discount: −${formatMoney(bill.discount)}`);
  lines.push(`*Total: ${formatMoney(bill.total)}* (${bill.payments.map((p) => paymentLabel[p.method]).join(' + ')})`);
  if (bill.tax_total) lines.push(`GST included: ${formatMoney(bill.tax_total)}`);
  if (bill.savings_vs_mrp > 0) lines.push(`You saved ${formatMoney(bill.savings_vs_mrp)}`);
  if (store.receipt_footer) lines.push('', store.receipt_footer);
  return `https://wa.me/${phone}?text=${encodeURIComponent(lines.join('\n'))}`;
}
