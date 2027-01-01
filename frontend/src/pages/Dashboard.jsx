import { useEffect, useState } from 'react';
import BarChart from '../components/BarChart';
import Icon from '../components/Icon';
import PeriodPicker from '../components/ui/PeriodPicker';
import {
  downloadCsv, formatCount, formatDay, formatHour, formatMoney, formatMoneyShort, formatMoneyWhole, formatPercent,
  formatQuantity, formatTime, paymentLabel, periodRange, rangeLabel, rangeLength,
} from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const METRICS = {
  revenue: { label: 'Sales', axis: formatMoneyShort },
  profit: { label: 'Profit', axis: formatMoneyShort },
  bills: { label: 'Bills', axis: (value) => formatCount(value) },
};

function comparisonLabel(period, start, end) {
  if (period === 'today') return 'vs yesterday';
  const days = rangeLength(start, end);
  return days === 1 ? 'vs previous day' : `vs previous ${days} days`;
}

function Delta({ current, previous, unit = 'percent', comparison, inverse = false }) {
  let text;
  let direction = 0;
  if (unit === 'points') {
    const change = current - previous;
    direction = Math.sign(Math.round(change * 10));
    text = `${Math.abs(change).toFixed(1)} pts`;
  } else if (previous === 0) {
    direction = current > 0 ? 1 : 0;
    text = current > 0 ? 'New' : 'No change';
  } else {
    const change = ((current - previous) / Math.abs(previous)) * 100;
    direction = Math.sign(Math.round(change * 10));
    text = `${Math.abs(change).toFixed(1)}%`;
  }
  const good = inverse ? direction < 0 : direction > 0;
  const tone = direction === 0 ? '' : good ? 'is-up' : 'is-down';
  return (
    <p className={`kpi-delta ${tone}`}>
      {direction !== 0 && <span aria-hidden="true">{direction > 0 ? '▲' : '▼'}</span>}
      <span className="visually-hidden">{direction > 0 ? 'Up' : direction < 0 ? 'Down' : ''}</span>
      {text} <span className="kpi-delta-context">{comparison}</span>
    </p>
  );
}

function Kpi({ label, value, hint, delta }) {
  return (
    <div className="kpi-card">
      <p className="kpi-label">{label}</p>
      <p className="kpi-value">{value}</p>
      {delta}
      {hint && <p className="kpi-hint">{hint}</p>}
    </div>
  );
}

function trendTooltip(point, granularity) {
  return (
    <>
      <strong>{granularity === 'hour' ? `${formatHour(point.key)} – ${formatHour((Number(point.key) + 1) % 24)}` : formatDay(point.key)}</strong>
      <dl>
        <dt>Sales</dt><dd>{formatMoney(point.revenue)}</dd>
        <dt>Profit</dt><dd>{formatMoney(point.profit)}</dd>
        <dt>Bills</dt><dd>{formatCount(point.bills)}</dd>
      </dl>
    </>
  );
}

/** A small ranked table with a share bar, for payments, categories and cashiers. */
function BreakdownCard({ title, subtitle, rows, total, label = (row) => row.name, showProfit = false }) {
  return (
    <section className="admin-card">
      <div className="admin-card-heading"><div><h2>{title}</h2><p>{subtitle}</p></div></div>
      {rows.length ? (
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th scope="col">Name</th><th scope="col" className="num">Bills</th><th scope="col" className="num">Sales</th>{showProfit && <th scope="col" className="num">Profit</th>}<th scope="col" className="num">Share</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.name}>
                <td><span className="item-name">{label(row)}</span><span className="share-bar" aria-hidden="true"><span style={{ width: `${total ? (row.revenue / total) * 100 : 0}%` }} /></span></td>
                <td className="num">{formatCount(row.bills)}</td>
                <td className="num">{formatMoney(row.revenue)}</td>
                {showProfit && <td className="num">{formatMoney(row.profit ?? 0)}</td>}
                <td className="num">{total ? formatPercent((row.revenue / total) * 100) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : <p className="admin-empty">No sales in this period.</p>}
    </section>
  );
}

export default function Dashboard() {
  const [period, setPeriod] = useState('today');
  const [range, setRange] = useState(() => periodRange('today'));
  const [metric, setMetric] = useState('revenue');
  const [start, end] = range;
  const { data: report, error, loading, reload } = useApi(() => api.report(start, end), [start, end]);
  const [updatedAt, setUpdatedAt] = useState(null);

  useEffect(() => { if (report) setUpdatedAt(new Date()); }, [report]);
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') reload(); };
    document.addEventListener('visibilitychange', refresh);
    return () => document.removeEventListener('visibilitychange', refresh);
  }, [reload]);

  const comparison = comparisonLabel(period, start, end);

  function exportReport() {
    const k = report.kpis;
    const money = (paise) => (paise / 100).toFixed(2);
    downloadCsv(`sales-report-${start}-to-${end}.csv`, [
      ['Sales report', rangeLabel(start, end)], [],
      ['Sales (incl. GST)', money(k.revenue)], ['GST collected', money(k.tax)], ['Net sales (excl. GST)', money(k.net_sales)],
      ['Cost of goods', money(k.cost)], ['Gross profit', money(k.profit)], ['Margin %', k.margin], ['Bills', k.bills],
      ['Average bill', money(Math.round(k.avg_bill))], ['Returns (credit notes)', k.returns], ['Refunded', money(k.return_amount)], ['Discounts given', money(k.discounts)], ['Cancelled bills', k.voids], ['Cancelled amount', money(k.void_amount)], [],
      ['GST rate %', 'Taxable value', 'CGST', 'SGST', 'Total GST'],
      ...report.gst.map((row) => [row.rate, money(row.taxable), money(Math.floor(row.tax / 2)), money(row.tax - Math.floor(row.tax / 2)), money(row.tax)]), [],
      ['Payment method', 'Bills', 'Amount'], ...report.payments.map((row) => [paymentLabel[row.name] || row.name, row.bills, money(row.revenue)]), [],
      ['Category', 'Bills', 'Sales', 'Profit'], ...report.categories.map((row) => [row.name, row.bills, money(row.revenue), money(row.profit ?? 0)]), [],
      ['Cashier', 'Bills', 'Sales'], ...report.cashiers.map((row) => [row.name, row.bills, money(row.revenue)]), [],
      ['Product', 'Quantity', 'Unit', 'Sales', 'Profit', 'Margin %'], ...report.top_products.map((row) => [row.name, row.quantity, row.unit, money(row.revenue), money(row.profit), row.cost_known ? row.margin : '']),
    ]);
  }

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Dashboard</h1>
          <p>Sales, profit and GST for {rangeLabel(start, end)}, after returns.</p>
        </div>
        <div className="admin-actions">
          <p className="updated-at" role="status">{loading ? 'Updating…' : updatedAt ? `Updated ${formatTime(updatedAt)}` : ''}</p>
          <button type="button" className="secondary-button" onClick={reload}><Icon name="refresh" size={16} /> Refresh</button>
          <button type="button" className="primary-button" disabled={!report} onClick={exportReport}><Icon name="download" size={16} /> Export report</button>
        </div>
      </div>
      <PeriodPicker period={period} range={range} onChange={(id, next) => { setPeriod(id); setRange(next); }} />

      {error && !report && (
        <section className="admin-card admin-empty" role="status">
          Could not load the dashboard: {error.message}
          <button type="button" className="text-button" onClick={reload}>Try again</button>
        </section>
      )}
      {!report && !error && <section className="admin-card"><p className="admin-empty" role="status">Loading dashboard…</p></section>}

      {report && (
        <div className="admin-stack">
          {report.items_missing_cost.length > 0 && (
            <div className="admin-alert" role="status">
              <Icon name="alert" size={18} />
              <p>
                Profit is overstated: these items were sold without a cost price, so they count as zero cost:{' '}
                <strong>{report.items_missing_cost.slice(0, 8).join(', ')}{report.items_missing_cost.length > 8 ? ` and ${report.items_missing_cost.length - 8} more` : ''}</strong>.{' '}
                <a className="text-button" href="#/products">Set cost prices</a>
              </p>
            </div>
          )}

          <section className="kpi-grid" aria-label="Key figures">
            <Kpi label="Sales" value={formatMoneyWhole(report.kpis.revenue)}
              hint={`Incl. ${formatMoneyWhole(report.kpis.tax)} GST${report.kpis.returns ? ` · ${formatMoneyWhole(report.kpis.return_amount)} refunded on ${report.kpis.returns} ${report.kpis.returns === 1 ? 'return' : 'returns'}` : ''}`}
              delta={<Delta current={report.kpis.revenue} previous={report.previous.revenue} comparison={comparison} />} />
            <Kpi label="Gross profit" value={formatMoneyWhole(report.kpis.profit)} hint={`Cost of goods ${formatMoneyWhole(report.kpis.cost)}`}
              delta={<Delta current={report.kpis.profit} previous={report.previous.profit} comparison={comparison} />} />
            <Kpi label="Margin" value={formatPercent(report.kpis.margin)} hint="On sales excl. GST"
              delta={<Delta current={report.kpis.margin} previous={report.previous.margin} unit="points" comparison={comparison} />} />
            <Kpi label="Bills" value={formatCount(report.kpis.bills)}
              delta={<Delta current={report.kpis.bills} previous={report.previous.bills} comparison={comparison} />} />
            <Kpi label="Average bill" value={formatMoney(Math.round(report.kpis.avg_bill))}
              delta={<Delta current={report.kpis.avg_bill} previous={report.previous.avg_bill} comparison={comparison} />} />
            <Kpi label="Discounts & cancellations" value={formatMoneyWhole(report.kpis.discounts)}
              hint={`${report.kpis.voids} cancelled ${report.kpis.voids === 1 ? 'bill' : 'bills'} (${formatMoneyWhole(report.kpis.void_amount)})`}
              delta={<Delta current={report.kpis.discounts} previous={report.previous.discounts} comparison={comparison} inverse />} />
          </section>

          <section className="admin-card" aria-labelledby="trend-title">
            <div className="admin-card-heading">
              <div>
                <h2 id="trend-title">{METRICS[metric].label} {report.granularity === 'hour' ? 'by hour' : 'by day'}</h2>
                <p>Hover a bar for sales, profit and bills.</p>
              </div>
              <div className="segmented" role="group" aria-label="Chart metric">
                {Object.entries(METRICS).map(([id, option]) => (
                  <button key={id} type="button" aria-pressed={metric === id} onClick={() => setMetric(id)}>{option.label}</button>
                ))}
              </div>
            </div>
            <BarChart data={report.trend} getValue={(point) => point[metric]}
              getLabel={(point) => (report.granularity === 'hour' ? formatHour(point.key) : formatDay(point.key))}
              formatAxis={METRICS[metric].axis} renderTooltip={(point) => trendTooltip(point, report.granularity)}
              ariaLabel={`${METRICS[metric].label} ${report.granularity === 'hour' ? 'by hour' : 'by day'}. A table view follows.`} />
            <details className="chart-table">
              <summary>View as table</summary>
              <div className="table-scroll">
                <table className="data-table">
                  <thead><tr><th scope="col">{report.granularity === 'hour' ? 'Hour' : 'Date'}</th><th scope="col" className="num">Sales</th><th scope="col" className="num">Profit</th><th scope="col" className="num">Bills</th></tr></thead>
                  <tbody>
                    {report.trend.map((point) => (
                      <tr key={point.key}><td>{report.granularity === 'hour' ? formatHour(point.key) : formatDay(point.key)}</td><td className="num">{formatMoney(point.revenue)}</td><td className="num">{formatMoney(point.profit)}</td><td className="num">{point.bills}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </section>

          <div className="admin-two-column">
            <section className="admin-card">
              <div className="admin-card-heading"><div><h2>Top products</h2><p>Top 10 by sales. Export the report for the top 25.</p></div></div>
              {report.top_products.length ? (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead><tr><th scope="col">Product</th><th scope="col" className="num">Qty</th><th scope="col" className="num">Sales</th><th scope="col" className="num">Profit</th><th scope="col" className="num">Margin</th></tr></thead>
                    <tbody>
                      {report.top_products.slice(0, 10).map((item) => (
                        <tr key={item.name}>
                          <td><span className="item-name">{item.name}</span><span className="share-bar" aria-hidden="true"><span style={{ width: `${(item.revenue / report.top_products[0].revenue) * 100}%` }} /></span></td>
                          <td className="num">{formatQuantity(item.quantity, item.unit)}</td>
                          <td className="num">{formatMoney(item.revenue)}</td>
                          <td className="num">{formatMoney(item.profit)}{!item.cost_known && <span className="cost-flag" title="No cost price"> *</span>}</td>
                          <td className="num">{item.cost_known ? formatPercent(item.margin) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="admin-empty">No sales in this period.</p>}
            </section>
            <div className="admin-stack">
              <BreakdownCard title="Payment methods" subtitle="Match against the cash drawer, UPI and card settlements." rows={report.payments}
                total={report.payments.reduce((sum, row) => sum + row.revenue, 0)} label={(row) => paymentLabel[row.name] || row.name} />
              {report.granularity === 'day' && (
                <section className="admin-card">
                  <div className="admin-card-heading"><div><h2>Peak hours</h2><p>Sales by hour of day across the period.</p></div></div>
                  <BarChart data={report.hourly} getValue={(point) => point.revenue} getLabel={(point) => formatHour(point.key)}
                    formatAxis={formatMoneyShort} renderTooltip={(point) => trendTooltip(point, 'hour')} ariaLabel="Sales by hour of day" height={190} />
                </section>
              )}
            </div>
          </div>

          <div className="admin-two-column">
            <BreakdownCard title="Categories" subtitle="Sales after discounts, including GST." rows={report.categories} total={report.kpis.revenue} showProfit />
            <div className="admin-stack">
              <BreakdownCard title="Cashiers" subtitle="Paid bills by who billed them." rows={report.cashiers} total={report.kpis.revenue} />
              <section className="admin-card">
                <div className="admin-card-heading"><div><h2>GST summary</h2><p>Output tax by rate, split into CGST and SGST.</p></div></div>
                {report.gst.length ? (
                  <div className="table-scroll"><table className="data-table">
                    <thead><tr><th scope="col">Rate</th><th scope="col" className="num">Taxable value</th><th scope="col" className="num">CGST</th><th scope="col" className="num">SGST</th></tr></thead>
                    <tbody>
                      {report.gst.map((row) => (
                        <tr key={row.rate}><td>{row.rate}%</td><td className="num">{formatMoney(row.taxable)}</td><td className="num">{formatMoney(Math.floor(row.tax / 2))}</td><td className="num">{formatMoney(row.tax - Math.floor(row.tax / 2))}</td></tr>
                      ))}
                    </tbody>
                    <tfoot><tr><th scope="row">Total</th><td className="num">{formatMoney(report.gst.reduce((s, r) => s + r.taxable, 0))}</td><td className="num" colSpan={2}>{formatMoney(report.kpis.tax)} GST</td></tr></tfoot>
                  </table></div>
                ) : <p className="admin-empty">No sales in this period.</p>}
              </section>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
