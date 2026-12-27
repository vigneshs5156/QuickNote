import { useState } from 'react';
import Icon from '../components/Icon';
import { useApp } from '../lib/appContext';
import { downloadCsv, formatCount, formatDate, formatMoney, isoDate } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const money = (paise) => (paise / 100).toFixed(2);
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** 05-Apr-2026: the date format the GST offline tool expects. Dates are taken in Indian time. */
function gstDate(value) {
  const local = new Date(new Date(value).getTime() + (330 + new Date(value).getTimezoneOffset()) * 60000);
  return `${String(local.getDate()).padStart(2, '0')}-${MONTHS[local.getMonth()]}-${local.getFullYear()}`;
}

function monthRange(month) {
  const [year, m] = month.split('-').map(Number);
  return [isoDate(new Date(year, m - 1, 1)), isoDate(new Date(year, m, 0))];
}

function quarterRange(month) {
  const [year, m] = month.split('-').map(Number);
  const first = Math.floor((m - 1) / 3) * 3;
  return [isoDate(new Date(year, first, 1)), isoDate(new Date(year, first + 3, 0))];
}

function previousMonth() {
  const now = new Date();
  const date = new Date(now.getFullYear(), now.getMonth() - (now.getDate() <= 11 ? 1 : 0), 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

/** GSTR-1 figures for a month or quarter, with CSV files laid out like the GST offline tool's sheets. */
export default function Gst() {
  const { settings } = useApp();
  // Returns for a month are filed by the 11th of the next one, so until then the page opens on last month.
  const [month, setMonth] = useState(previousMonth);
  const [span, setSpan] = useState('month');
  const [start, end] = span === 'month' ? monthRange(month) : quarterRange(month);
  const { data: report, error, loading } = useApi(() => api.gstReport(start, end), [start, end]);
  const tag = `${start}-to-${end}`;

  const files = report && {
    b2b: () => downloadCsv(`gstr1-b2b-${tag}.csv`, [
      ['GSTIN/UIN of Recipient', 'Receiver Name', 'Invoice Number', 'Invoice date', 'Invoice Value', 'Place Of Supply', 'Reverse Charge', 'Applicable % of Tax Rate', 'Invoice Type', 'E-Commerce GSTIN', 'Rate', 'Taxable Value', 'Cess Amount'],
      ...report.b2b.flatMap((invoice) => invoice.rates.map((rate) => [
        invoice.buyer_gstin, invoice.buyer_name, invoice.invoice_no, gstDate(invoice.date), money(invoice.value), invoice.place_of_supply,
        'N', '', 'Regular B2B', '', rate.rate, money(rate.taxable), '0.00',
      ])),
    ]),
    b2cs: () => downloadCsv(`gstr1-b2cs-${tag}.csv`, [
      ['Type', 'Place Of Supply', 'Rate', 'Applicable % of Tax Rate', 'Taxable Value', 'Cess Amount', 'E-Commerce GSTIN'],
      ...report.b2cs.map((row) => ['OE', placeOfSupply(report.gstin), row.rate, '', money(row.taxable), '0.00', '']),
    ]),
    cdnr: () => downloadCsv(`gstr1-cdnr-${tag}.csv`, [
      ['GSTIN/UIN of Recipient', 'Receiver Name', 'Note Number', 'Note Date', 'Note Type', 'Place Of Supply', 'Reverse Charge', 'Note Supply Type', 'Note Value', 'Applicable % of Tax Rate', 'Rate', 'Taxable Value', 'Cess Amount'],
      ...report.credit_notes_b2b.flatMap((note) => note.rates.map((rate) => [
        note.buyer_gstin, '', note.note_no, gstDate(note.date), 'C', placeOfSupply(report.gstin), 'N', 'Regular B2B', money(note.value), '', rate.rate, money(rate.taxable), '0.00',
      ])),
    ]),
    hsn: (supply) => downloadCsv(`gstr1-hsn-${supply.toLowerCase()}-${tag}.csv`, [
      ['HSN', 'Description', 'UQC', 'Total Quantity', 'Total Value', 'Rate', 'Taxable Value', 'Integrated Tax Amount', 'Central Tax Amount', 'State/UT Tax Amount', 'Cess Amount'],
      ...report.hsn.filter((row) => row.supply === supply).map((row) => [
        row.hsn_code, row.description, row.uqc, row.quantity, money(row.value), row.rate, money(row.taxable), '0.00', money(row.cgst), money(row.sgst), '0.00',
      ]),
    ]),
    docs: () => downloadCsv(`gstr1-docs-${tag}.csv`, [
      ['Nature of Document', 'Sr. No. From', 'Sr. No. To', 'Total Number', 'Cancelled'],
      ...report.documents.map((doc) => [doc.kind, doc.first, doc.last, doc.total, doc.cancelled]),
    ]),
  };

  function downloadAll() {
    files.b2b(); files.b2cs(); files.cdnr(); files.hsn('B2B'); files.hsn('B2C'); files.docs();
  }

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>GST returns</h1>
          <p>GSTR-1 figures for {formatDate(start)} – {formatDate(end)}, after returns. Give the CSV files to your accountant or upload them with the GST offline tool.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" disabled={!report} onClick={downloadAll}><Icon name="download" size={16} /> Download all CSVs</button>
        </div>
      </div>
      <div className="admin-toolbar">
        <div className="segmented" role="group" aria-label="Return period">
          <button type="button" aria-pressed={span === 'month'} onClick={() => setSpan('month')}>Month</button>
          <button type="button" aria-pressed={span === 'quarter'} onClick={() => setSpan('quarter')}>Quarter</button>
        </div>
        <label className="field inline-field"><span className="visually-hidden">Month</span>
          <input type="month" value={month} max={isoDate(new Date()).slice(0, 7)} onChange={(event) => event.target.value && setMonth(event.target.value)} />
        </label>
        {loading && <span className="updated-at" role="status">Loading…</span>}
      </div>

      {error && <p className="form-message is-error" role="alert">{error.message}</p>}
      {report && (
        <div className="admin-stack">
          {!settings.gstin && (
            <div className="admin-alert" role="status"><Icon name="alert" size={18} /><p>Your store's GSTIN is not set, so invoices print as bills of supply. <a className="text-button" href="#/settings">Add it in Settings</a>.</p></div>
          )}
          {report.missing_hsn.length > 0 && (
            <div className="admin-alert" role="status">
              <Icon name="alert" size={18} />
              <p>These products were sold without an HSN code, which GSTR-1's HSN summary needs: <strong>{report.missing_hsn.slice(0, 8).join(', ')}{report.missing_hsn.length > 8 ? ` and ${report.missing_hsn.length - 8} more` : ''}</strong>. <a className="text-button" href="#/products">Add HSN codes</a> (new bills will carry them).</p>
            </div>
          )}

          <section className="kpi-grid" aria-label="Totals">
            <div className="kpi-card"><p className="kpi-label">Taxable value</p><p className="kpi-value">{formatMoney(report.totals.taxable)}</p></div>
            <div className="kpi-card"><p className="kpi-label">CGST</p><p className="kpi-value">{formatMoney(report.totals.cgst)}</p></div>
            <div className="kpi-card"><p className="kpi-label">SGST</p><p className="kpi-value">{formatMoney(report.totals.sgst)}</p></div>
            <div className="kpi-card"><p className="kpi-label">B2B invoices</p><p className="kpi-value">{formatCount(report.b2b.length)}</p></div>
            <div className="kpi-card"><p className="kpi-label">Credit notes</p><p className="kpi-value">{formatCount(report.credit_notes_b2b.length + report.credit_notes_b2c.length)}</p></div>
          </section>

          <Section title="B2B invoices (4A)" subtitle="Sales to registered businesses, with their GSTIN." onDownload={files.b2b} empty={!report.b2b.length}>
            <table className="data-table">
              <thead><tr><th scope="col">Invoice</th><th scope="col">Date</th><th scope="col">Buyer</th><th scope="col" className="num">Value</th><th scope="col" className="num">Taxable</th><th scope="col" className="num">GST</th></tr></thead>
              <tbody>
                {report.b2b.map((invoice) => (
                  <tr key={invoice.invoice_no}>
                    <td>{invoice.invoice_no}</td><td className="nowrap">{gstDate(invoice.date)}</td>
                    <td>{invoice.buyer_name}<small className="line-meta">{invoice.buyer_gstin}</small></td>
                    <td className="num">{formatMoney(invoice.value)}</td>
                    <td className="num">{formatMoney(invoice.rates.reduce((s, r) => s + r.taxable, 0))}</td>
                    <td className="num">{formatMoney(invoice.rates.reduce((s, r) => s + r.cgst + r.sgst, 0))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>

          <Section title="B2C sales by rate (7)" subtitle="Everything sold to consumers, less their returns." onDownload={files.b2cs} empty={!report.b2cs.length}>
            <RateTable rows={report.b2cs} />
          </Section>

          <Section title="Credit notes (9B)" subtitle="Returns in this period. B2C returns are already taken off the B2C figures above." onDownload={files.cdnr}
            empty={!report.credit_notes_b2b.length && !report.credit_notes_b2c.length} downloadLabel="B2B CSV">
            <table className="data-table">
              <thead><tr><th scope="col">Credit note</th><th scope="col">Date</th><th scope="col">Against invoice</th><th scope="col">Buyer</th><th scope="col" className="num">Value</th></tr></thead>
              <tbody>
                {[...report.credit_notes_b2b, ...report.credit_notes_b2c].map((note) => (
                  <tr key={note.note_no}><td>{note.note_no}</td><td className="nowrap">{gstDate(note.date)}</td><td>{note.invoice_no}</td><td>{note.buyer_gstin || 'Consumer'}</td><td className="num">{formatMoney(note.value)}</td></tr>
                ))}
              </tbody>
            </table>
          </Section>

          <Section title="HSN summary (12)" subtitle="By HSN code and rate, split into B2B and B2C as GSTR-1 asks." empty={!report.hsn.length}
            actions={<><button type="button" className="secondary-button" onClick={() => files.hsn('B2B')}><Icon name="download" size={16} /> B2B CSV</button><button type="button" className="secondary-button" onClick={() => files.hsn('B2C')}><Icon name="download" size={16} /> B2C CSV</button></>}>
            <table className="data-table">
              <thead><tr><th scope="col">Supply</th><th scope="col">HSN</th><th scope="col">Description</th><th scope="col">UQC</th><th scope="col" className="num">Qty</th><th scope="col" className="num">Rate</th><th scope="col" className="num">Taxable</th><th scope="col" className="num">CGST</th><th scope="col" className="num">SGST</th></tr></thead>
              <tbody>
                {report.hsn.map((row) => (
                  <tr key={`${row.supply}-${row.hsn_code}-${row.rate}-${row.uqc}`}>
                    <td>{row.supply}</td><td>{row.hsn_code || <span className="badge is-warning">Missing</span>}</td><td>{row.description}</td><td>{row.uqc}</td>
                    <td className="num">{formatCount(row.quantity)}</td><td className="num">{row.rate}%</td><td className="num">{formatMoney(row.taxable)}</td>
                    <td className="num">{formatMoney(row.cgst)}</td><td className="num">{formatMoney(row.sgst)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>

          <Section title="Documents issued (13)" subtitle="The invoice and credit note numbers used in this period." onDownload={files.docs} empty={!report.documents.length}>
            <table className="data-table">
              <thead><tr><th scope="col">Document</th><th scope="col">From</th><th scope="col">To</th><th scope="col" className="num">Total</th><th scope="col" className="num">Cancelled</th></tr></thead>
              <tbody>{report.documents.map((doc) => <tr key={doc.kind}><td>{doc.kind}</td><td>{doc.first}</td><td>{doc.last}</td><td className="num">{doc.total}</td><td className="num">{doc.cancelled}</td></tr>)}</tbody>
            </table>
          </Section>
          <p className="hint">All sales are reported as intra-state (CGST + SGST), as goods sold at the counter are supplied where the shop is. Check the figures with your accountant before filing.</p>
        </div>
      )}
    </>
  );
}

function placeOfSupply(gstin) {
  return gstin ? `${gstin.slice(0, 2)}-${STATE_NAMES[gstin.slice(0, 2)] || ''}` : '';
}

const STATE_NAMES = {
  '01': 'Jammu and Kashmir', '02': 'Himachal Pradesh', '03': 'Punjab', '04': 'Chandigarh', '05': 'Uttarakhand', '06': 'Haryana',
  '07': 'Delhi', '08': 'Rajasthan', '09': 'Uttar Pradesh', 10: 'Bihar', 11: 'Sikkim', 12: 'Arunachal Pradesh', 13: 'Nagaland',
  14: 'Manipur', 15: 'Mizoram', 16: 'Tripura', 17: 'Meghalaya', 18: 'Assam', 19: 'West Bengal', 20: 'Jharkhand', 21: 'Odisha',
  22: 'Chhattisgarh', 23: 'Madhya Pradesh', 24: 'Gujarat', 26: 'Dadra and Nagar Haveli and Daman and Diu', 27: 'Maharashtra',
  29: 'Karnataka', 30: 'Goa', 31: 'Lakshadweep', 32: 'Kerala', 33: 'Tamil Nadu', 34: 'Puducherry', 35: 'Andaman and Nicobar Islands',
  36: 'Telangana', 37: 'Andhra Pradesh', 38: 'Ladakh',
};

function Section({ title, subtitle, onDownload, downloadLabel = 'CSV', actions, empty, children }) {
  return (
    <section className="admin-card">
      <div className="admin-card-heading">
        <div><h2>{title}</h2><p>{subtitle}</p></div>
        <div className="admin-actions">
          {actions || (onDownload && <button type="button" className="secondary-button" onClick={onDownload}><Icon name="download" size={16} /> {downloadLabel}</button>)}
        </div>
      </div>
      {empty ? <p className="admin-empty">Nothing in this period.</p> : <div className="table-scroll">{children}</div>}
    </section>
  );
}

function RateTable({ rows }) {
  return (
    <table className="data-table">
      <thead><tr><th scope="col">Rate</th><th scope="col" className="num">Taxable value</th><th scope="col" className="num">CGST</th><th scope="col" className="num">SGST</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.rate}><td>{row.rate}%</td><td className="num">{formatMoney(row.taxable)}</td><td className="num">{formatMoney(row.cgst)}</td><td className="num">{formatMoney(row.sgst)}</td></tr>)}</tbody>
    </table>
  );
}
