import { useState } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { adminService } from '../services/adminService';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Button, Card, Checkbox, ConfirmationDialog, DataTable, ErrorState, IconButton, Input, Modal } from '../components/ui';
import { notify } from '../utils/notify';

export default function AdminRoles() {
  useDocumentTitle('Roles');
  const roles = useAsync(() => adminService.roles(), []);
  const perms = useAsync(() => adminService.permissions(), []);
  const [editing, setEditing] = useState(null);
  const [creating, setCreating] = useState(false);
  const [removing, setRemoving] = useState(null);
  const [name, setName] = useState('');
  const [picked, setPicked] = useState(new Set());
  const [busy, setBusy] = useState(false);

  const toggle = (p) => (e) => setPicked((s) => { const n = new Set(s); if (e.target.checked) n.add(p); else n.delete(p); return n; });
  const run = async (fn, ok, done) => {
    setBusy(true);
    try { await fn(); notify.success(ok); done(); roles.reload(); } catch (e) { notify.error(e.userMessage); } finally { setBusy(false); }
  };
  const PermissionList = () => (
    <div className="stack" style={{ gap: 10 }}>
      {(perms.data || []).map((p) => <Checkbox key={p.name} checked={picked.has(p.name)} onChange={toggle(p.name)} label={<><code>{p.name}</code> <span className="muted">{p.description}</span></>} />)}
    </div>
  );

  if (roles.error) return <ErrorState message={roles.error} onRetry={roles.reload} />;
  return (
    <>
      <PageHeader path="~/admin/roles" title="Roles" subtitle="A role is a set of permissions. The ADMIN role always holds every permission and cannot be edited."
        actions={<Button variant="primary" icon={Plus} onClick={() => { setName(''); setPicked(new Set()); setCreating(true); }}>New role</Button>} />
      <Card flush>
        <DataTable loading={roles.loading} rows={roles.data || []} rowKey={(r) => r.id}
          columns={[
            { key: 'name', header: 'role', render: (r) => <><code>{r.name}</code> {r.builtIn && <Badge>built-in</Badge>}</> },
            { key: 'permissions', header: 'permissions', render: (r) => <div className="row wrap">{r.permissions.map((p) => <Badge key={p} tone="info">{p}</Badge>)}</div> },
            { key: 'actions', header: '', render: (r) => (
              <div className="row">
                <IconButton icon={Pencil} label={r.name === 'ADMIN' ? 'ADMIN is fixed' : 'Edit permissions'} disabled={r.name === 'ADMIN'} onClick={() => { setEditing(r); setPicked(new Set(r.permissions)); }} />
                <IconButton icon={Trash2} label={r.builtIn ? 'Built-in roles cannot be deleted' : 'Delete role'} disabled={r.builtIn} onClick={() => setRemoving(r)} />
              </div>) },
          ]} />
      </Card>
      <Modal open={creating} onClose={() => setCreating(false)} title="New role"
        footer={<><Button variant="ghost" onClick={() => setCreating(false)}>Cancel</Button><Button variant="primary" loading={busy} disabled={!name.trim()} onClick={() => run(() => adminService.createRole(name, [...picked]), 'Role created.', () => setCreating(false))}>Create role</Button></>}>
        <div className="stack"><Input label="Name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} hint="Stored in upper case; other characters become underscores." /><PermissionList /></div>
      </Modal>
      <Modal open={!!editing} onClose={() => setEditing(null)} title={`Permissions of ${editing?.name || ''}`}
        footer={<><Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => run(() => adminService.setPermissions(editing.id, [...picked]), 'Changes saved successfully.', () => setEditing(null))}>Save permissions</Button></>}>
        <PermissionList />
      </Modal>
      <ConfirmationDialog open={!!removing} danger busy={busy} title="Delete this role?" confirmLabel="Delete role"
        message={`Everyone holding ${removing?.name} loses it, and their sessions get a new token.`}
        onConfirm={() => run(() => adminService.deleteRole(removing.id), 'Role deleted.', () => setRemoving(null))} onCancel={() => setRemoving(null)} />
    </>
  );
}
