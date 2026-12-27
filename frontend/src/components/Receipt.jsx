import { createPortal } from 'react-dom';
import { formatCount, formatDateTime, formatMoney, paymentLabel } from '../lib/format';

/** 80 mm thermal receipt. GST is split equally into CGST and SGST (intra-state sale). */
export default function Receipt({ bill, store }) {
  const units = bill.items.reduce((sum, item) => sum + (item.unit === 'pcs' || item.unit === 'pack' ? item.quantity : 1), 0);
  return (
    <div className={`receipt ${bill.status === 'void' ? 'is-void' : ''}`}>
      <header className="receipt-store">
        <strong>{store.name}</strong>
        {store.address && <p>{store.address}</p>}
        {store.phone && <p>Ph: {store.phone}</p>}
        {store.gstin && <p>GSTIN: {store.gstin}</p>}
        <p className="receipt-title">{bill.tax_total ? 'TAX INVOICE' : 'BILL OF SUPPLY'}</p>
      </header>
      {bill.status === 'void' && <p className="receipt-void">CANCELLED — {bill.void_reason}</p>}
      <dl className="receipt-meta">
        <dt>Bill no</dt><dd>{bill.number}</dd>
        <dt>Date</dt><dd>{formatDateTime(bill.created_at)}</dd>
        <dt>Cashier</dt><dd>{bill.cashier_name}</dd>
        {bill.customer_phone && <><dt>Customer</dt><dd>{[bill.customer_name, bill.customer_phone].filter(Boolean).join(' · ')}</dd></>}
      </dl>
      <table className="receipt-items">
        <thead><tr><th>Item</th><th>Qty</th><th>Rate</th><th>Amt</th></tr></thead>
        <tbody>
          {bill.items.map((item, index) => (
            <tr key={index}>
              <td>{item.name}{item.mrp && item.mrp > item.unit_price ? <small> MRP {formatMoney(item.mrp)}</small> : null}</td>
              <td>{formatCount(item.quantity)}{item.unit === 'pcs' ? '' : ` ${item.unit}`}</td>
              <td>{(item.unit_price / 100).toFixed(2)}</td>
              <td>{(item.line_total / 100).toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="receipt-totals">
        <dt>Items {bill.items.length} · Qty {formatCount(units)}</dt><dd>{formatMoney(bill.subtotal)}</dd>
        {bill.discount > 0 && <><dt>Discount</dt><dd>−{formatMoney(bill.discount)}</dd></>}
        {bill.round_off !== 0 && <><dt>Round off</dt><dd>{bill.round_off > 0 ? '+' : '−'}{formatMoney(Math.abs(bill.round_off))}</dd></>}
        <dt className="receipt-grand">TOTAL</dt><dd className="receipt-grand">{formatMoney(bill.total)}</dd>
        {bill.payments.map((payment) => (
          <PaymentRow key={payment.method} payment={payment} bill={bill} />
        ))}
      </dl>
      {bill.tax_total > 0 && (
        <table className="receipt-gst">
          <thead><tr><th>GST%</th><th>Taxable</th><th>CGST</th><th>SGST</th></tr></thead>
          <tbody>
            {bill.tax_breakup.filter((row) => row.tax > 0).map((row) => {
              const cgst = Math.floor(row.tax / 2);
              return (
                <tr key={row.rate}>
                  <td>{row.rate}</td><td>{(row.taxable / 100).toFixed(2)}</td>
                  <td>{(cgst / 100).toFixed(2)}</td><td>{((row.tax - cgst) / 100).toFixed(2)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {bill.savings_vs_mrp > 0 && <p className="receipt-savings">You saved {formatMoney(bill.savings_vs_mrp)}</p>}
      {store.receipt_footer && <p className="receipt-footer">{store.receipt_footer}</p>}
    </div>
  );
}

function PaymentRow({ payment, bill }) {
  const label = `${paymentLabel[payment.method]}${payment.reference ? ` (${payment.reference})` : ''}`;
  if (payment.method === 'cash' && bill.cash_tendered) {
    return (
      <>
        <dt>Cash received</dt><dd>{formatMoney(bill.cash_tendered)}</dd>
        <dt>Change</dt><dd>{formatMoney(bill.change_due)}</dd>
      </>
    );
  }
  return <><dt>{label}</dt><dd>{formatMoney(payment.amount)}</dd></>;
}

/** Renders its children only for printing; the screen never shows them. */
export function PrintArea({ children }) {
  return createPortal(<div className="print-area">{children}</div>, document.body);
}
