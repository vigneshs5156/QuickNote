import { useCallback, useEffect, useMemo, useState } from 'react';
import GettingStarted from './components/GettingStarted';
import Icon from './components/Icon';
import MobileNav from './components/MobileNav';
import { AppContext, hasRole } from './lib/appContext';
import { roleLabel } from './lib/format';
import { api, rememberedStore, session, setUnauthorizedHandler } from './services/api';
import SignIn from './pages/SignIn';
import Pos from './pages/Pos';
import Bills from './pages/Bills';
import Dashboard from './pages/Dashboard';
import Gst from './pages/Gst';
import Products from './pages/Products';
import Inventory from './pages/Inventory';
import Customers from './pages/Customers';
import Staff from './pages/Staff';
import Settings from './pages/Settings';
import Plan from './pages/Plan';
import { formatDate } from './lib/format';
import './admin.css';
import './app.css';
import './mobile.css';

// Store-facing plans are hidden while pricing is being finalized.
const STORE_PLAN_PAGE_ENABLED = false;

const PAGES = [
  { id: 'pos', label: 'Billing', icon: 'receipt', role: 'cashier', Component: Pos },
  { id: 'bills', label: 'Bills', icon: 'history', role: 'cashier', Component: Bills },
  { id: 'dashboard', label: 'Dashboard', icon: 'chart', role: 'manager', Component: Dashboard },
  { id: 'gst', label: 'GST', icon: 'file', role: 'manager', Component: Gst },
  { id: 'products', label: 'Products', icon: 'tag', role: 'manager', Component: Products },
  { id: 'inventory', label: 'Stock', icon: 'box', role: 'manager', Component: Inventory },
  { id: 'customers', label: 'Customers', icon: 'users', role: 'manager', Component: Customers },
  { id: 'staff', label: 'Staff', icon: 'lock', role: 'owner', Component: Staff },
  ...(STORE_PLAN_PAGE_ENABLED ? [{ id: 'plan', label: 'Plan', icon: 'card', role: 'owner', Component: Plan }] : []),
  { id: 'settings', label: 'Settings', icon: 'settings', role: 'cashier', Component: Settings },
];

function currentPageId() {
  return window.location.hash.replace(/^#\/?/, '').split(/[/?]/)[0] || 'pos';
}

export default function App() {
  const [boot, setBoot] = useState({ status: 'loading' }); // loading | signed-out | ready | error
  const [user, setUser] = useState(null);
  const [settings, setSettings] = useState(null);
  const [subscription, setSubscription] = useState(null); // owners only, for the reminder banner
  const [pageId, setPageId] = useState(currentPageId);

  const loadSession = useCallback(async () => {
    try {
      if (!session.token()) {
        setBoot({ status: 'signed-out' });
        return;
      }
      const [me, store] = await Promise.all([api.me(), api.settings()]);
      rememberedStore.set(store.code, store.name);
      setSubscription(STORE_PLAN_PAGE_ENABLED && me.role === 'owner' ? await api.subscription().catch(() => null) : null);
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
      setBoot((current) => (current.status === 'signed-out' ? current : { status: 'signed-out' }));
    });
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    const onHashChange = () => {
      setPageId(currentPageId());
      window.scrollTo(0, 0); // a new page starts at its top, not where the last one was scrolled to
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const signOut = useCallback(async () => {
    await api.logout().catch(() => {});
    session.clear();
    setUser(null);
    setBoot({ status: 'signed-out' });
  }, []);

  const context = useMemo(() => ({ user, setUser, settings, setSettings, subscription, setSubscription, signOut }), [user, settings, subscription, signOut]);

  if (boot.status === 'loading') return <p className="boot-message" role="status">Loading…</p>;
  if (boot.status === 'error') {
    return (
      <p className="boot-message" role="alert">
        {boot.message} <button type="button" className="text-button" onClick={() => { setBoot({ status: 'loading' }); loadSession(); }}>Try again</button>
      </p>
    );
  }
  if (boot.status === 'signed-out') {
    return <SignIn onSignedIn={() => { setBoot({ status: 'loading' }); loadSession(); }} />;
  }

  const allowed = PAGES.filter((page) => hasRole(user, page.role));
  const page = allowed.find((entry) => entry.id === pageId) || allowed[0];
  const { Component } = page;

  return (
    <AppContext.Provider value={context}>
      <header className="site-header has-tab-bar">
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
      <OfflineBanner />
      {STORE_PLAN_PAGE_ENABLED && page.id !== 'plan' && <PlanReminder subscription={subscription} />}
      {user.role === 'owner' && <GettingStarted storeCode={settings.code} pageId={page.id} />}
      <main className={`workspace ${page.id === 'pos' ? 'pos-workspace' : 'admin-workspace'}`}>
        <Component key={page.id} />
      </main>
      <MobileNav pages={allowed} pageId={page.id} user={user} onSignOut={signOut} />
    </AppContext.Provider>
  );
}

/** Owners see this when a trial is about to end or a payment is due. */
function PlanReminder({ subscription: s }) {
  if (!s) return null;
  let text;
  if (s.state === 'grace') text = `Your ${s.plan.name} plan has ended. Pay by ${formatDate(s.ends_at)} to keep it; after that the store moves to the Free plan.`;
  else if (s.state === 'trial' && s.days_left <= 7) text = `Your free trial ends ${s.days_left ? `in ${s.days_left} ${s.days_left === 1 ? 'day' : 'days'}` : 'today'}. Choose a plan to keep everything you use now.`;
  else if (s.state === 'paid' && s.days_left <= 7) text = `Your ${s.plan.name} plan ends on ${formatDate(s.ends_at)}.`;
  if (!text) return null;
  return (
    <div className={`plan-reminder${s.state === 'grace' ? ' is-due' : ''}`} role="status">
      <Icon name="alert" size={17} /><span>{text}</span><a href="#/plan">See plans</a>
    </div>
  );
}

/** Bills are saved on the server, so the counter needs to know at once when the connection drops. */
function OfflineBanner() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update); };
  }, []);
  if (online) return null;
  return (
    <div className="offline-banner" role="alert">
      <Icon name="alert" size={17} /><span>No internet connection. Bills can't be saved until it's back. Keep the cart: nothing is lost.</span>
    </div>
  );
}
