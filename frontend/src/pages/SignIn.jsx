import { useEffect, useState } from 'react';
import ForgotPassword from '../components/ForgotPassword';
import Icon from '../components/Icon';
import { api, rememberedStore, session } from '../services/api';

/** "Fresh Mart, T. Nagar" → "fresh-mart-t-nagar": a suggestion for the store code. */
function suggestCode(name) {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+/, '').slice(0, 30).replace(/-+$/, '');
}

/** Sign in to a store with its store code, or open a new store with its owner account. */
export default function SignIn({ onSignedIn }) {
  const remembered = rememberedStore.get();
  const [mode, setMode] = useState('signin'); // signin | signup | forgot
  const [signupEnabled, setSignupEnabled] = useState(false);
  const [form, setForm] = useState({
    store_code: remembered?.code || '', store_name: '', full_name: '', username: '', email: '', password: '', confirm: '',
  });
  const [codeEdited, setCodeEdited] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const signingUp = mode === 'signup';

  useEffect(() => {
    api.status().then((status) => setSignupEnabled(status.signup_enabled)).catch(() => {});
  }, []);

  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });
  const setStoreName = (event) => {
    const name = event.target.value;
    setForm({ ...form, store_name: name, store_code: codeEdited ? form.store_code : suggestCode(name) });
  };
  const setStoreCode = (event) => {
    setCodeEdited(true);
    setForm({ ...form, store_code: event.target.value.toLowerCase().replace(/\s+/g, '-') });
  };

  function switchMode(next) {
    setMode(next);
    setError('');
    setNotice('');
    setCodeEdited(false);
    setForm({ ...form, store_code: next === 'signin' ? remembered?.code || '' : suggestCode(form.store_name), password: '', confirm: '' });
  }

  async function submit(event) {
    event.preventDefault();
    setError('');
    setNotice('');
    if (signingUp && form.password !== form.confirm) {
      setError('The two passwords do not match.');
      return;
    }
    setBusy(true);
    const code = form.store_code.trim().toLowerCase();
    try {
      const result = signingUp
        ? await api.signup({ store_name: form.store_name, store_code: code, full_name: form.full_name, username: form.username, email: form.email, password: form.password })
        : await api.login(code, form.username, form.password);
      session.set(result.token);
      rememberedStore.set(code, signingUp ? form.store_name : remembered?.code === code ? remembered.name : '');
      onSignedIn(result.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (mode === 'forgot') {
    return (
      <main className="signin-page">
        <ForgotPassword icon="receipt" title="Forgot your password?" withStoreCode minLength={8}
          who="Store owners only: managers and cashiers, ask your owner to reset your password in Staff."
          initial={{ store_code: form.store_code, username: form.username }}
          requestCode={({ store_code, username }) => api.forgotPassword(store_code, username)}
          resetPassword={({ store_code, username }, code, password) => api.resetPassword(store_code, username, code, password)}
          onDone={({ store_code, username }) => {
            switchMode('signin');
            setForm((current) => ({ ...current, store_code, username, password: '', confirm: '' }));
            setNotice('Password changed. Sign in with your new password.');
          }}
          onCancel={() => switchMode('signin')} />
      </main>
    );
  }

  const heading = signingUp ? 'Create your store' : remembered?.name || 'QuickNote';
  return (
    <main className="signin-page">
      <form className="admin-card signin-card" onSubmit={submit}>
        <span className="brand-mark signin-mark"><Icon name="receipt" size={22} /></span>
        <h1>{heading}</h1>
        <p>{signingUp ? 'Set up your shop and its owner account. You can add cashiers and managers after this.' : 'Sign in to start billing.'}</p>
        {signingUp && (
          <label className="field"><span>Store name</span><input required autoFocus maxLength={120} value={form.store_name} onChange={setStoreName} placeholder="e.g. Fresh Mart" /></label>
        )}
        <label className="field">
          <span>Store code</span>
          <input required minLength={3} maxLength={30} pattern="[A-Za-z0-9]([A-Za-z0-9\-]*[A-Za-z0-9])?" autoCapitalize="none" autoComplete="organization"
            autoFocus={!signingUp && !form.store_code} value={form.store_code} onChange={signingUp ? setStoreCode : set('store_code')} placeholder="e.g. fresh-mart" />
          {signingUp && <small className="field-hint">Your staff type this to sign in. Letters, numbers and hyphens.</small>}
        </label>
        {signingUp && <label className="field"><span>Your name</span><input required maxLength={80} value={form.full_name} onChange={set('full_name')} /></label>}
        <label className="field">
          <span>Username</span>
          <input required autoFocus={!signingUp && Boolean(form.store_code)} autoComplete="username" autoCapitalize="none" value={form.username} onChange={set('username')} />
        </label>
        <label className="field">
          <span>Password{signingUp && ' (at least 8 characters)'}</span>
          <input required type="password" minLength={signingUp ? 8 : undefined} autoComplete={signingUp ? 'new-password' : 'current-password'} value={form.password} onChange={set('password')} />
        </label>
        {!signingUp && (
          <p className="signin-forgot"><button type="button" className="text-button" onClick={() => switchMode('forgot')}>Forgot password?</button></p>
        )}
        {signingUp && <label className="field"><span>Confirm password</span><input required type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} /></label>}
        {signingUp && (
          <label className="field">
            <span>Recovery email (recommended)</span>
            <input type="email" maxLength={254} autoComplete="email" value={form.email} onChange={set('email')} placeholder="you@example.com" />
            <small className="field-hint">If you forget your password, we email a code here. Only you see it.</small>
          </label>
        )}
        {signingUp && (
          <p className="field-hint">By creating a store you agree to the <a href="#/legal/terms" target="_blank" rel="noopener">terms of service</a> and <a href="#/legal/privacy" target="_blank" rel="noopener">privacy policy</a>.</p>
        )}
        {notice && <p className="form-message is-success" role="status">{notice}</p>}
        {error && <p className="form-message is-error" role="alert">{error}</p>}
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Please wait…' : signingUp ? 'Create store' : 'Sign in'}</button>
        {signingUp ? (
          <p>Already have a store? <button type="button" className="text-button" onClick={() => switchMode('signin')}>Sign in</button></p>
        ) : signupEnabled && (
          <p>New here? <button type="button" className="text-button" onClick={() => switchMode('signup')}>Create your store</button></p>
        )}
      </form>
      <p className="legal-links"><a href="#/legal/terms">Terms</a> · <a href="#/legal/privacy">Privacy</a> · <a href="#/legal/refunds">Refunds</a></p>
    </main>
  );
}
