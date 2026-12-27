import { actionLabel, describeDetail } from '../../lib/activity';
import { formatDateTime } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { adminApi } from '../../services/api';

/** What platform admins have done, newest first. */
export default function AdminActivity() {
  const { data, error, loading } = useApi(() => adminApi.audit({ limit: 300 }), []);
  return (
    <>
      <div className="page-heading"><h1>Activity</h1><p>The latest 300 things admins did: sign-ins, suspensions, password resets and notes.</p></div>
      <section className="admin-card">
        {error && <p className="form-message is-error" role="alert">{error.message}</p>}
        {data?.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th scope="col">When</th><th scope="col">Admin</th><th scope="col">What</th><th scope="col">Store</th><th scope="col">Details</th></tr></thead>
              <tbody>
                {data.map((entry) => (
                  <tr key={entry.id}>
                    <td className="nowrap">{formatDateTime(entry.created_at)}</td>
                    <td>{entry.admin_name}</td>
                    <td>{actionLabel(entry.action)}</td>
                    <td>{entry.store_code || '—'}</td>
                    <td className="audit-detail">{describeDetail(entry.detail)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{loading ? 'Loading…' : 'Nothing yet.'}</p>}
      </section>
    </>
  );
}
