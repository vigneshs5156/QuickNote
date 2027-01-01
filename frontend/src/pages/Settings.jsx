import { useState } from 'react';
import Icon from '../components/Icon';
import { hasRole, useApp } from '../lib/appContext';
import { actionLabel, describeDetail } from '../lib/activity';
import { formatDateTime } from '../lib/format';
import { useApi } from '../lib/useApi';
import { saveBlob } from '../lib/gst';
import { api } from '../services/api';

export default function Settings() {
  const { user } = useApp();
  const isOwner = hasRole(user, 'owner');
  return (
    <>
      <div className="page-heading"><h1>Settings</h1><p>{isOwner ? 'Store details, billing rules, your password and recovery email, and the activity log.' : 'Change your password.'}</p></div>
      <div className="admin-stack">
        {isOwner && <StoreForm />}
        <PasswordForm />
        {isOwner && <RecoveryEmailForm />}
        {isOwner && <DataExport />}
        {isOwner && <ActivityLog />}
        <p className="hint legal-links">
          <a href="#/legal/terms">Terms of service</a> · <a href="#/legal/privacy">Privacy policy</a> · <a href="#/legal/refunds">Cancellation &amp; refunds</a>
        </p>
      </div>
    </>
  );
}

function StoreForm() {
  const { settings, setSettings } = useApp();
  const [form, setForm] = useState(settings);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const saved = await api.saveSettings({ ...form, cashier_max_discount_percent: Number(form.cashier_max_discount_percent) || 0 });
      setSettings(saved);
      setForm(saved);
      setMessage({ tone: 'success', text: 'Saved. Receipts use the new details from the next bill.' });
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="admin-card form-grid" onSubmit={submit}>
      <div className="admin-card-heading span-2"><div><h2>Store details</h2><p>Printed at the top and bottom of every receipt.</p></div></div>
      <label className="field"><span>Store name</span><input required maxLength={120} value={form.name} onChange={set('name')} /></label>
      <label className="field"><span>Store code (staff type this to sign in)</span><input readOnly value={form.code} /></label>
      <label className="field"><span>Phone</span><input maxLength={40} value={form.phone} onChange={set('phone')} /></label>
      <label className="field span-2"><span>Address</span><input maxLength={300} value={form.address} onChange={set('address')} /></label>
      <label className="field"><span>GSTIN</span><input maxLength={20} value={form.gstin} onChange={set('gstin')} placeholder="e.g. 33ABCDE1234F1Z5" /></label>
      <label className="field"><span>Receipt footer</span><input maxLength={300} value={form.receipt_footer} onChange={set('receipt_footer')} /></label>
      <label className="field">
        <span>Invoice number prefix (optional, up to 4 letters)</span>
        <input maxLength={4} value={form.invoice_prefix || ''} placeholder="e.g. FM" onChange={(event) => setForm({ ...form, invoice_prefix: event.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '') })} />
        <small className="line-meta">Invoices are numbered {(form.invoice_prefix ? `${form.invoice_prefix}/` : '')}25-26/1, 2, 3… starting again each April, as GST asks. A new prefix applies from the next bill.</small>
      </label>
      <div className="admin-card-heading span-2"><div><h2>Billing rules</h2></div></div>
      <label className="field"><span>Most discount a cashier can give (%)</span><input inputMode="decimal" value={form.cashier_max_discount_percent} onChange={set('cashier_max_discount_percent')} /></label>
      <label className="switch"><input type="checkbox" checked={form.round_to_rupee} onChange={set('round_to_rupee')} /><span>Round bills to the nearest rupee</span></label>
      {message && <p className={`form-message is-${message.tone} span-2`} role="status">{message.text}</p>}
      <div className="dialog-footer is-inline span-2"><button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save store settings'}</button></div>
    </form>
  );
}

function PasswordForm() {
  const [form, setForm] = useState({ current: '', next: '', confirm: '' });
  const [message, setMessage] = useState(null);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    if (form.next !== form.confirm) { setMessage({ tone: 'error', text: 'The new passwords do not match.' }); return; }
    try {
      await api.changePassword(form.current, form.next);
      setForm({ current: '', next: '', confirm: '' });
      setMessage({ tone: 'success', text: 'Password changed.' });
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    }
  }

  return (
    <form className="admin-card form-grid" onSubmit={submit}>
      <div className="admin-card-heading span-2"><div><h2>Your password</h2></div></div>
      <label className="field span-2"><span>Current password</span><input required type="password" autoComplete="current-password" value={form.current} onChange={set('current')} /></label>
      <label className="field"><span>New password (at least 8 characters)</span><input required minLength={8} type="password" autoComplete="new-password" value={form.next} onChange={set('next')} /></label>
      <label className="field"><span>Confirm new password</span><input required type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} /></label>
      {message && <p className={`form-message is-${message.tone} span-2`} role="status">{message.text}</p>}
      <div className="dialog-footer is-inline span-2"><button type="submit" className="primary-button">Change password</button></div>
    </form>
  );
}

function RecoveryEmailForm() {
  const { user, setUser } = useApp();
  const [form, setForm] = useState({ email: user.email || '', password: '' });
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const saved = await api.setRecoveryEmail(form.email.trim(), form.password);
      setUser(saved);
      setForm({ email: saved.email, password: '' });
      setMessage({ tone: 'success', text: saved.email ? `Saved. If you forget your password, a code goes to ${saved.email}.` : 'Recovery email removed.' });
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="admin-card form-grid" onSubmit={submit}>
      <div className="admin-card-heading span-2">
        <div><h2>Recovery email</h2><p>If you forget your password, choose “Forgot password?” on the sign-in page and we email a 6-digit code here. Without one, only QuickNote support can reset it.</p></div>
      </div>
      <label className="field"><span>Email</span><input type="email" maxLength={254} autoComplete="email" value={form.email} onChange={set('email')} placeholder="you@example.com" /></label>
      <label className="field"><span>Your password, to confirm</span><input required type="password" autoComplete="current-password" value={form.password} onChange={set('password')} /></label>
      {!user.email && !message && <p className="form-message is-warning span-2" role="status">No recovery email yet.</p>}
      {message && <p className={`form-message is-${message.tone} span-2`} role="status">{message.text}</p>}
      <div className="dialog-footer is-inline span-2"><button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save email'}</button></div>
    </form>
  );
}

function DataExport() {
  const [state, setState] = useState({ busy: false, message: null });

  async function download() {
    setState({ busy: true, message: null });
    try {
      saveBlob(await api.exportAll(), 'quicknote-export.zip');
      setState({ busy: false, message: { tone: 'success', text: 'Downloaded. Keep the file somewhere safe: it has your customers\' phone numbers.' } });
    } catch (err) {
      setState({ busy: false, message: { tone: 'error', text: err.message } });
    }
  }

  return (
    <section className="admin-card">
      <div className="admin-card-heading">
        <div><h2>Your data</h2><p>Download everything in your store (products, bills, returns, customers, stock history, staff and the activity log) as CSV files in one ZIP. It opens in Excel. Your data is yours: take a copy any time.</p></div>
        <div className="admin-actions"><button type="button" className="secondary-button" disabled={state.busy} onClick={download}><Icon name="download" size={16} /> {state.busy ? 'Preparing…' : 'Download all data'}</button></div>
      </div>
      {state.message && <p className={`form-message is-${state.message.tone}`} role="status">{state.message.text}</p>}
    </section>
  );
}

function ActivityLog() {
  const { data, loading } = useApi(() => api.audit(300), []);
  return (
    <section className="admin-card">
      <div className="admin-card-heading"><div><h2>Activity log</h2><p>The latest 300 sensitive actions: cancellations, discounts, price, stock and staff changes.</p></div></div>
      {data?.length ? (
        <div className="table-scroll">
          <table className="data-table stack-table">
            <thead><tr><th scope="col">When</th><th scope="col">Who</th><th scope="col">What</th><th scope="col">Details</th></tr></thead>
            <tbody>
              {data.map((entry) => (
                <tr key={entry.id}>
                  <td data-label="When" className="nowrap">{formatDateTime(entry.created_at)}</td>
                  <td data-label="Who">{entry.user_name}</td>
                  <td data-label="What">{actionLabel(entry.action)}</td>
                  <td data-label="Details" className="audit-detail">{describeDetail(entry.detail)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="admin-empty">{loading ? 'Loading…' : 'No activity yet.'}</p>}
    </section>
  );
}
