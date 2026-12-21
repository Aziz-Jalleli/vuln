import { useState } from 'react';
import { Pencil, ShieldCheck, ShieldOff } from 'lucide-react';
import { adminService } from '../services/adminService';
import { useAuth } from '../store/authStore';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Button, Card, Checkbox, ConfirmationDialog, DataTable, ErrorState, IconButton, Modal, Pagination } from '../components/ui';
import { notify } from '../utils/notify';

export default function AdminUsers() {
  useDocumentTitle('Users');
  const me = useAuth((s) => s.user);
  const [page, setPage] = useState(0);
  const users = useAsync(() => adminService.users(page, 20), [page]);
  const roles = useAsync(() => adminService.roles(), []);
  const [editing, setEditing] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [toggle, setToggle] = useState(null);
  const [busy, setBusy] = useState(false);

  const openEdit = (u) => { setEditing(u); setPicked(new Set(u.roles)); };
  const saveRoles = async () => {
    setBusy(true);
    try { await adminService.setRoles(editing.id, [...picked]); notify.success('Roles updated.'); setEditing(null); users.reload(); } catch (e) { notify.error(e.userMessage); } finally { setBusy(false); }
  };
  const confirmToggle = async () => {
    setBusy(true);
    try {
      await adminService.setEnabled(toggle.id, !toggle.enabled);
      notify.success(toggle.enabled ? 'Account disabled.' : 'Account enabled.');
      setToggle(null); users.reload();
    } catch (e) { notify.error(e.userMessage); setToggle(null); } finally { setBusy(false); }
  };

  if (users.error) return <ErrorState message={users.error} onRetry={users.reload} />;
  const pageData = users.data;
  return (
    <>
      <PageHeader path="~/admin/users" title="Users" subtitle="Assign roles and disable accounts. Changes apply to the person's next token, which is issued right away." />
      <Card flush>
        <DataTable loading={users.loading} rows={pageData?.content || []} rowKey={(r) => r.id}
          columns={[
            { key: 'email', header: 'email', render: (r) => <><div>{r.email}</div><div className="dim">{r.displayName}</div></> },
            { key: 'roles', header: 'roles', render: (r) => <div className="row wrap">{r.roles.map((x) => <Badge key={x} tone={x === 'ADMIN' ? 'warn' : 'info'}>{x}</Badge>)}</div> },
            { key: 'emailVerified', header: 'email', render: (r) => <Badge tone={r.emailVerified ? 'ok' : 'warn'}>{r.emailVerified ? 'confirmed' : 'unconfirmed'}</Badge> },
            { key: 'enabled', header: 'account', render: (r) => <Badge tone={r.enabled ? 'ok' : 'danger'}>{r.enabled ? 'enabled' : 'disabled'}</Badge> },
            { key: 'actions', header: '', render: (r) => (
              <div className="row">
                <IconButton icon={Pencil} label="Edit roles" onClick={() => openEdit(r)} />
                <IconButton icon={r.enabled ? ShieldOff : ShieldCheck} label={r.enabled ? 'Disable account' : 'Enable account'} disabled={r.id === me.id} onClick={() => setToggle(r)} />
              </div>) },
          ]} />
        {pageData && <Pagination page={pageData.number} totalPages={pageData.totalPages} onChange={setPage} />}
      </Card>
      <Modal open={!!editing} onClose={() => setEditing(null)} title={`Roles for ${editing?.email || ''}`}
        footer={<><Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button><Button variant="primary" loading={busy} onClick={saveRoles}>Save roles</Button></>}>
        <div className="stack" style={{ gap: 10 }}>
          {(roles.data || []).map((r) => (
            <Checkbox key={r.id} label={r.name} checked={picked.has(r.name)}
              onChange={(e) => setPicked((s) => { const n = new Set(s); if (e.target.checked) n.add(r.name); else n.delete(r.name); return n; })} />
          ))}
        </div>
      </Modal>
      <ConfirmationDialog open={!!toggle} danger={toggle?.enabled} busy={busy} confirmLabel={toggle?.enabled ? 'Disable account' : 'Enable account'}
        title={toggle?.enabled ? 'Disable this account?' : 'Enable this account?'}
        message={toggle?.enabled ? `${toggle?.email} is signed out everywhere and cannot sign in until the account is enabled again.` : `${toggle?.email} can sign in again.`}
        onConfirm={confirmToggle} onCancel={() => setToggle(null)} />
    </>
  );
}
