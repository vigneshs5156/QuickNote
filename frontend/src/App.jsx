import { useCallback, useEffect, useMemo, useState } from 'react';
import Icon from './components/Icon';
import { AppContext, hasRole } from './lib/appContext';
import { roleLabel } from './lib/format';
import { api, session, setUnauthorizedHandler } from './services/api';
import SignIn from './pages/SignIn';
import Pos from './pages/Pos';
import Bills from './pages/Bills';
import Dashboard from './pages/Dashboard';
import Products from './pages/Products';
import Inventory from './pages/Inventory';
import Customers from './pages/Customers';
import Staff from './pages/Staff';
import Settings from './pages/Settings';
import './admin.css';
import './app.css';

const PAGES = [
  { id: 'pos', label: 'Billing', icon: 'receipt', role: 'cashier', Component: Pos },
  { id: 'bills', label: 'Bills', icon: 'history', role: 'cashier', Component: Bills },
  { id: 'dashboard', label: 'Dashboard', icon: 'chart', role: 'manager', Component: Dashboard },
  { id: 'products', label: 'Products', icon: 'tag', role: 'manager', Component: Products },
  { id: 'inventory', label: 'Stock', icon: 'box', role: 'manager', Component: Inventory },
  { id: 'customers', label: 'Customers', icon: 'users', role: 'manager', Component: Customers },
  { id: 'staff', label: 'Staff', icon: 'lock', role: 'owner', Component: Staff },
  { id: 'settings', label: 'Settings', icon: 'settings', role: 'cashier', Component: Settings },
];

function currentPageId() {
  return window.location.hash.replace(/^#\/?/, '').split(/[/?]/)[0] || 'pos';
}

export default function App() {
  const [boot, setBoot] = useState({ status: 'loading' }); // loading | signed-out | ready | error
  const [user, setUser] = useState(null);
  const [settings, setSettings] = useState(null);
  const [pageId, setPageId] = useState(currentPageId);

  const loadSession = useCallback(async () => {
    try {
      const status = await api.status();
      if (status.needs_setup || !session.token()) {
        setBoot({ status: 'signed-out', needsSetup: status.needs_setup, storeName: status.store_name });
        return;
      }
      const [me, store] = await Promise.all([api.me(), api.settings()]);
      setUser(me);
      setSettings(store);
      setBoot({ status: 'ready' });
    } catch (error) {
      if (error.status === 401) return; // handled by the unauthorized handler
      setBoot({ status: 'error', message: error.message });
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      setBoot((current) => (current.status === 'signed-out' ? current : { status: 'signed-out', needsSetup: false, storeName: settings?.name }));
    });
    loadSession();
  }, [loadSession]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onHashChange = () => setPageId(currentPageId());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const signOut = useCallback(async () => {
    await api.logout().catch(() => {});
    session.clear();
    setUser(null);
    setBoot({ status: 'signed-out', needsSetup: false, storeName: settings?.name });
  }, [settings]);

  const context = useMemo(() => ({ user, settings, setSettings, signOut }), [user, settings, signOut]);

  if (boot.status === 'loading') return <p className="boot-message" role="status">Loading…</p>;
  if (boot.status === 'error') {
    return (
      <p className="boot-message" role="alert">
        {boot.message} <button type="button" className="text-button" onClick={() => { setBoot({ status: 'loading' }); loadSession(); }}>Try again</button>
      </p>
    );
  }
  if (boot.status === 'signed-out') {
    return <SignIn needsSetup={boot.needsSetup} storeName={boot.storeName} onSignedIn={() => { setBoot({ status: 'loading' }); loadSession(); }} />;
  }

  const allowed = PAGES.filter((page) => hasRole(user, page.role));
  const page = allowed.find((entry) => entry.id === pageId) || allowed[0];
  const { Component } = page;

  return (
    <AppContext.Provider value={context}>
      <header className="site-header">
        <div className="header-inner app-header">
          <a href="#/pos" className="brand"><span className="brand-mark"><Icon name="receipt" size={18} /></span><span className="brand-name">{settings.name}</span></a>
          <nav aria-label="Main" className="app-nav">
            {allowed.map((entry) => (
              <a key={entry.id} href={`#/${entry.id}`} title={entry.label} aria-current={entry.id === page.id ? 'page' : undefined}>
                <Icon name={entry.icon} size={17} /><span>{entry.label}</span>
              </a>
            ))}
          </nav>
          <div className="user-chip">
            <span><strong>{user.full_name}</strong><small>{roleLabel[user.role]}</small></span>
            <button type="button" className="header-button" onClick={signOut} title="Sign out"><Icon name="logout" size={17} /><span className="visually-hidden">Sign out</span></button>
          </div>
        </div>
      </header>
      <main className={`workspace ${page.id === 'pos' ? 'pos-workspace' : 'admin-workspace'}`}>
        <Component key={page.id} />
      </main>
    </AppContext.Provider>
  );
}
