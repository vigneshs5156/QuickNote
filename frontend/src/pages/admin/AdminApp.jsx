import { useCallback, useEffect, useState } from 'react';
import ForgotPassword from '../../components/ForgotPassword';
import Icon from '../../components/Icon';
import { adminApi, adminSession, setAdminUnauthorizedHandler } from '../../services/api';
import AdminActivity from './AdminActivity';
import Payments from './Payments';
import Plans from './Plans';
import Stores from './Stores';

const PAGES = [
  { id: 'stores', hash: '#/admin', label: 'Stores', icon: 'bag', Component: Stores },
  { id: 'plans', hash: '#/admin/plans', label: 'Plans', icon: 'tag', Component: Plans },
  { id: 'payments', hash: '#/admin/payments', label: 'Payments', icon: 'card', Component: Payments },
  { id: 'activity', hash: '#/admin/activity', label: 'Activity', icon: 'history', Component: AdminActivity },
];

const pageFromHash = () => PAGES.find((page) => page.id !== 'stores' && window.location.hash.startsWith(page.hash))?.id || 'stores';

/** The platform admin console at #/admin: every store on the service. Separate sign-in from the stores. */
export default function AdminApp() {
  const [admin, setAdmin] = useState(null);
  const [boot, setBoot] = useState('loading'); // loading | signed-out | ready
  const [pageId, setPageId] = useState(pageFromHash);

  const load = useCallback(async () => {
    if (!adminSession.token()) {
      setBoot('signed-out');
      return;
    }
    try {
      setAdmin(await adminApi.me());
      setBoot('ready');
    } catch {
      setBoot('signed-out');
    }
  }, []);

  useEffect(() => {
    document.title = 'QuickNote admin';
    setAdminUnauthorizedHandler(() => { setAdmin(null); setBoot('signed-out'); });
    load();
    const onHashChange = () => setPageId(pageFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [load]);

  async function signOut() {
    await adminApi.logout().catch(() => {});
    adminSession.clear();
    setAdmin(null);
    setBoot('signed-out');
  }

  if (boot === 'loading') return <p className="boot-message" role="status">Loading…</p>;
  if (boot === 'signed-out') return <AdminSignIn onSignedIn={(signedIn) => { setAdmin(signedIn); setBoot('ready'); }} />;

  const page = PAGES.find((entry) => entry.id === pageId);
  const { Component } = page;
  return (
    <>
      <header className="site-header is-admin">
        <div className="header-inner app-header">
          <a href="#/admin" className="brand"><span className="brand-mark"><Icon name="lock" size={18} /></span><span className="brand-name">QuickNote admin</span></a>
          <nav aria-label="Admin" className="app-nav">
            {PAGES.map((entry) => (
              <a key={entry.id} href={entry.hash} aria-current={entry.id === page.id ? 'page' : undefined}>
                <Icon name={entry.icon} size={17} /><span>{entry.label}</span>
              </a>
            ))}
          </nav>
          <div className="user-chip">
            <span><strong>{admin.full_name}</strong><small>Platform admin</small></span>
            <button type="button" className="header-button" onClick={signOut} title="Sign out"><Icon name="logout" size={17} /><span className="visually-hidden">Sign out</span></button>
          </div>
        </div>
      </header>
      <main className="workspace admin-workspace">
        <Component key={page.id} />
      </main>
    </>
  );
}

function AdminSignIn({ onSignedIn }) {
  const [form, setForm] = useState({ username: '', password: '' });
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [forgot, setForgot] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    setError('');
    setNotice('');
    setBusy(true);
    try {
      const result = await adminApi.login(form.username, form.password);
      adminSession.set(result.token);
      onSignedIn(result.admin);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (forgot) {
    return (
      <main className="signin-page">
        <ForgotPassword icon="lock" title="Forgot your admin password?" minLength={12}
          who="Your recovery email is set on the server with manage.py set-admin-email."
          initial={{ username: form.username }}
          requestCode={({ username }) => adminApi.forgotPassword(username)}
          resetPassword={({ username }, code, password) => adminApi.resetOwnPassword(username, code, password)}
          onDone={({ username }) => {
            setForm({ username, password: '' });
            setError('');
            setNotice('Password changed. Sign in with your new password.');
            setForgot(false);
          }}
          onCancel={() => { setNotice(''); setError(''); setForgot(false); }} />
      </main>
    );
  }

  return (
    <main className="signin-page">
      <form className="admin-card signin-card" onSubmit={submit}>
        <span className="brand-mark signin-mark"><Icon name="lock" size={22} /></span>
        <h1>QuickNote admin</h1>
        <p>For the team that runs QuickNote. Shops sign in on the <a href="#/">main page</a>.</p>
        <label className="field"><span>Username</span><input required autoFocus={!form.username} autoComplete="username" autoCapitalize="none" value={form.username} onChange={set('username')} /></label>
        <label className="field"><span>Password</span><input required autoFocus={Boolean(form.username)} type="password" autoComplete="current-password" value={form.password} onChange={set('password')} /></label>
        <p className="signin-forgot"><button type="button" className="text-button" onClick={() => { setError(''); setForgot(true); }}>Forgot password?</button></p>
        {notice && <p className="form-message is-success" role="status">{notice}</p>}
        {error && <p className="form-message is-error" role="alert">{error}</p>}
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Please wait…' : 'Sign in'}</button>
      </form>
    </main>
  );
}
