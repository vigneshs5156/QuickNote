import { useEffect, useState } from 'react';
import App from './App';
import AdminApp from './pages/admin/AdminApp';
import Legal from './pages/Legal';

function area() {
  const hash = window.location.hash;
  if (hash.startsWith('#/admin')) return { kind: 'admin' };
  const legal = /^#\/legal\/?([a-z]*)/.exec(hash);
  if (legal) return { kind: 'legal', page: legal[1] || 'terms' };
  return { kind: 'app' };
}

/** #/admin is the platform admin console, #/legal/… the public policies; everything else is the store app. */
export default function Root() {
  const [current, setCurrent] = useState(area);
  useEffect(() => {
    const onHashChange = () => setCurrent(area());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);
  if (current.kind === 'admin') return <AdminApp />;
  if (current.kind === 'legal') return <Legal page={current.page} />;
  return <App />;
}
