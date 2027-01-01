import { useState } from 'react';
import Icon from '../components/Icon';
import Dialog from '../components/ui/Dialog';
import { useApp } from '../lib/appContext';
import { roleLabel } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const ROLE_HELP = {
  cashier: 'Billing and reprints only. Cannot see cost, profit or reports.',
  manager: 'Everything a cashier can, plus reports, products, stock, customers and cancelling bills.',
  owner: 'Everything, including staff accounts and store settings.',
};

export default function Staff() {
  const { user: me } = useApp();
  const { data, reload } = useApi(() => api.users(), []);
  const [editing, setEditing] = useState(null); // null | 'new' | user

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Staff</h1>
          <p>Each person signs in with their own account, so every bill and change shows who did it.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Add staff</button>
        </div>
      </div>
      <section className="admin-card">
        <div className="table-scroll">
          <table className="data-table stack-table">
            <thead><tr><th scope="col">Name</th><th scope="col">Username</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col"><span className="visually-hidden">Edit</span></th></tr></thead>
            <tbody>
              {(data || []).map((user) => (
                <tr key={user.id} className={user.active ? '' : 'is-void-row'}>
                  <td data-label="Name"><span className="item-name">{user.full_name}{user.id === me.id && ' (you)'}</span></td>
                  <td data-label="Username">{user.username}</td>
                  <td data-label="Role">{roleLabel[user.role]}</td>
                  <td data-label="Status">{user.active ? <span className="badge is-success">Active</span> : <span className="badge">Disabled</span>}</td>
                  <td className="row-actions"><button type="button" className="text-button" onClick={() => setEditing(user)}>Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <Dialog open={Boolean(editing)} title={editing === 'new' ? 'Add staff' : `Edit ${editing?.full_name}`} onClose={() => setEditing(null)}>
        {editing && <StaffForm user={editing === 'new' ? null : editing} isSelf={editing !== 'new' && editing.id === me.id}
          onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
      </Dialog>
    </>
  );
}

function StaffForm({ user, isSelf, onCancel, onSaved }) {
  const [form, setForm] = useState({ full_name: user?.full_name || '', username: user?.username || '', role: user?.role || 'cashier', password: '', active: user?.active ?? true });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      if (user) {
        const changes = { full_name: form.full_name, role: form.role, active: form.active };
        if (form.password) changes.password = form.password;
        await api.updateUser(user.id, changes);
      } else {
        await api.createUser({ full_name: form.full_name, username: form.username, role: form.role, password: form.password });
      }
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <label className="field"><span>Full name</span><input required autoFocus maxLength={80} value={form.full_name} onChange={set('full_name')} /></label>
      {!user && <label className="field"><span>Username (letters, numbers, . _ -)</span><input required minLength={3} maxLength={40} autoCapitalize="none" value={form.username} onChange={set('username')} /></label>}
      <label className="field">
        <span>Role</span>
        <select className="select" value={form.role} onChange={set('role')} disabled={isSelf}>
          {Object.entries(roleLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <small className="line-meta">{ROLE_HELP[form.role]}</small>
      </label>
      <label className="field">
        <span>{user ? 'New password (leave empty to keep)' : 'Password (at least 8 characters)'}</span>
        <input type="password" autoComplete="new-password" minLength={8} required={!user} value={form.password} onChange={set('password')} />
      </label>
      {user && !isSelf && <label className="switch"><input type="checkbox" checked={form.active} onChange={set('active')} /><span>Account active (untick to block sign-in)</span></label>}
      {user && <p className="hint">Changing the role or password, or disabling the account, signs them out on every device.</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : user ? 'Save' : 'Add staff'}</button>
      </div>
    </form>
  );
}
