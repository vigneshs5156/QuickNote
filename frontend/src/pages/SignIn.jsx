import { useState } from 'react';
import Icon from '../components/Icon';
import { api, session } from '../services/api';

/** First-run owner setup when the store has no accounts; otherwise the sign-in form. */
export default function SignIn({ needsSetup, storeName, onSignedIn }) {
  const [form, setForm] = useState({ store_name: '', full_name: '', username: '', password: '', confirm: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    setError('');
    if (needsSetup && form.password !== form.confirm) {
      setError('The two passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const result = needsSetup
        ? await api.setup({ store_name: form.store_name, full_name: form.full_name, username: form.username, password: form.password })
        : await api.login(form.username, form.password);
      session.set(result.token);
      onSignedIn(result.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="signin-page">
      <form className="admin-card signin-card" onSubmit={submit}>
        <span className="brand-mark signin-mark"><Icon name="receipt" size={22} /></span>
        <h1>{needsSetup ? 'Set up your store' : storeName || 'QuickNote'}</h1>
        <p>{needsSetup ? 'Create the owner account. You can add cashiers and managers after this.' : 'Sign in to start billing.'}</p>
        {needsSetup && (
          <>
            <label className="field"><span>Store name</span><input required value={form.store_name} onChange={set('store_name')} placeholder="e.g. Fresh Mart" /></label>
            <label className="field"><span>Your name</span><input required value={form.full_name} onChange={set('full_name')} /></label>
          </>
        )}
        <label className="field"><span>Username</span><input required autoFocus autoComplete="username" autoCapitalize="none" value={form.username} onChange={set('username')} /></label>
        <label className="field">
          <span>Password{needsSetup && ' (at least 8 characters)'}</span>
          <input required type="password" minLength={needsSetup ? 8 : undefined} autoComplete={needsSetup ? 'new-password' : 'current-password'} value={form.password} onChange={set('password')} />
        </label>
        {needsSetup && <label className="field"><span>Confirm password</span><input required type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} /></label>}
        {error && <p className="form-message is-error" role="alert">{error}</p>}
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Please wait…' : needsSetup ? 'Create store' : 'Sign in'}</button>
      </form>
    </main>
  );
}
