import Dialog from './ui/Dialog';
import Icon from './Icon';
import Receipt, { PrintArea } from './Receipt';
import { useApp } from '../lib/appContext';
import { formatMoney } from '../lib/format';

/** A bill's receipt with Print. Bills are final once paid, so there is no cancel here. */
export default function BillDialog({ bill, onClose, primaryAction }) {
  const { settings } = useApp();

  return (
    <Dialog open={Boolean(bill)} title={bill ? `Bill #${bill.number}` : 'Bill'} onClose={onClose}
      footer={bill && (
        <>
          <span className="dialog-spacer" />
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
          <div className="receipt-preview"><Receipt bill={bill} store={settings} /></div>
          <PrintArea><Receipt bill={bill} store={settings} /></PrintArea>
        </>
      )}
    </Dialog>
  );
}
