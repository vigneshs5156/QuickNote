import { useEffect, useState } from 'react';
import App from './App';
import AdminApp from './pages/admin/AdminApp';

const isAdminHash = () => window.location.hash.startsWith('#/admin');

/** #/admin is the platform admin console; everything else is the store app. */
export default function Root() {
  const [admin, setAdmin] = useState(isAdminHash);
  useEffect(() => {
    const onHashChange = () => setAdmin(isAdminHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);
  return admin ? <AdminApp /> : <App />;
}
