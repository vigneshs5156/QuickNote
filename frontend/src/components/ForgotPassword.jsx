import { useState } from 'react';
import Icon from './Icon';

/**
 * "Forgot password?" in two steps: say who you are, then type the 6-digit code from the email with a new password.
 * Used by the store sign-in (store code + username) and the admin sign-in (username only).
 *
 * requestCode(identity) and resetPassword(identity, code, password) call the API; onDone(identity) returns to
 * sign-in with the new password ready to type.
 */
export default function ForgotPassword({ icon, title, who, withStoreCode, initial, minLength, requestCode, resetPassword, onDone, onCancel }) {
  const [step, setStep] = useState('ask'); // ask | code
  const [identity, setIdentity] = useState({ store_code: initial?.store_code || '', username: initial?.username || '' });
  const [form, setForm] = useState({ code: '', password: '', confirm: '' });
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);

  const setId = (field) => (event) => setIdentity({ ...identity, [field]: event.target.value });
  const set = (field) => (event) => setForm({ ...form, [field]: field === 'code' ? event.target.value.replace(/\D/g, '').slice(0, 6) : event.target.value });
  const clean = () => ({ store_code: identity.store_code.trim().toLowerCase(), username: identity.username.trim().toLowerCase() });

  async function run(action) {
    setBusy(true);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setMessage({ tone: 'error', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  const sendCode = (event) => {
    event?.preventDefault();
    return run(async () => {
      const result = await requestCode(clean());
      setStep('code');
      setForm({ code: '', password: '', confirm: '' });
      setMessage({ tone: 'success', text: result.detail });
    });
  };

  const submitReset = (event) => {
    event.preventDefault();
    if (form.password !== form.confirm) {
      setMessage({ tone: 'error', text: 'The two passwords do not match.' });
      return;
    }
    run(async () => {
      await resetPassword(clean(), form.code, form.password);
      onDone(clean());
    });
  };

  return (
    <form className="admin-card signin-card" onSubmit={step === 'ask' ? sendCode : submitReset}>
      <span className="brand-mark signin-mark"><Icon name={icon} size={22} /></span>
      <h1>{title}</h1>
      {step === 'ask' ? (
        <>
          <p>We'll email a 6-digit code to the recovery email on your account. {who}</p>
          {withStoreCode && (
            <label className="field"><span>Store code</span>
              <input required autoCapitalize="none" autoComplete="organization" autoFocus={!identity.store_code} value={identity.store_code} onChange={setId('store_code')} />
            </label>
          )}
          <label className="field"><span>Username</span>
            <input required autoCapitalize="none" autoComplete="username" autoFocus={!withStoreCode || Boolean(identity.store_code)} value={identity.username} onChange={setId('username')} />
          </label>
        </>
      ) : (
        <>
          <p>Check the email for <strong>{identity.username.trim().toLowerCase()}</strong>. The code works for 10 minutes.</p>
          <label className="field"><span>6-digit code</span>
            <input required autoFocus inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" className="otp-input"
              value={form.code} onChange={set('code')} placeholder="000000" />
          </label>
          <label className="field"><span>New password (at least {minLength} characters)</span>
            <input required type="password" minLength={minLength} autoComplete="new-password" value={form.password} onChange={set('password')} />
          </label>
          <label className="field"><span>Confirm new password</span>
            <input required type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} />
          </label>
        </>
      )}
      {message && <p className={`form-message is-${message.tone}`} role={message.tone === 'error' ? 'alert' : 'status'}>{message.text}</p>}
      <button type="submit" className="primary-button" disabled={busy}>
        {busy ? 'Please wait…' : step === 'ask' ? 'Email me a code' : 'Set new password'}
      </button>
      <p className="signin-links">
        <button type="button" className="text-button" onClick={onCancel}>Back to sign in</button>
        {step === 'code' && <button type="button" className="text-button" disabled={busy} onClick={() => sendCode()}>Send a new code</button>}
      </p>
    </form>
  );
}
