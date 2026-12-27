import { formatDate, formatMoney, paymentMethodLabel } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { adminApi } from '../../services/api';

/** Every payment stores have made, newest first. */
export default function Payments() {
  const { data, error, loading } = useApi(() => adminApi.payments(), []);
  const total = (data || []).reduce((sum, payment) => sum + payment.amount, 0);
  return (
    <>
      <div className="page-heading"><h1>Payments</h1><p>The latest 300 payments from stores, online and recorded by hand. Amounts include GST.</p></div>
      <section className="admin-card">
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {data?.length ? (
          <>
            <div className="admin-card-heading"><div><h2>{data.length} payments</h2><p>{formatMoney(total)} in all</p></div></div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Paid on</th><th scope="col">Store</th><th scope="col">Plan</th><th scope="col">Covers</th>
                    <th scope="col">Method</th><th scope="col">Reference</th><th scope="col" className="num">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {data.map((payment) => (
                    <tr key={payment.id}>
                      <td className="nowrap">{formatDate(payment.paid_at)}</td>
                      <td>{payment.store_code}</td>
                      <td>{payment.plan_name}, {payment.billing_period}</td>
                      <td className="nowrap">{formatDate(payment.period_start)} – {formatDate(payment.period_end)}</td>
                      <td>{paymentMethodLabel[payment.method] || payment.method}{payment.recorded_by && <small className="line-meta">by {payment.recorded_by}</small>}</td>
                      <td>{payment.reference || '—'}</td>
                      <td className="num">{formatMoney(payment.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : <p className="admin-empty">{loading ? 'Loading…' : 'No payments yet.'}</p>}
      </section>
    </>
  );
}
