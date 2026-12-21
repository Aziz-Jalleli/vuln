import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { useAuth } from '../store/authStore';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Button, Card, ConfirmationDialog } from '../components/ui';
import { notify } from '../utils/notify';

export default function Account() {
  useDocumentTitle('Account');
  const { user, logout, logoutEverywhere } = useAuth();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  const all = async () => {
    setBusy(true);
    try { await logoutEverywhere(); notify.info('Signed out everywhere.'); navigate('/login'); } catch (e) { notify.error(e.userMessage); setConfirm(false); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader path="~/account" title="Account" />
      <div className="stack" style={{ maxWidth: 760 }}>
        <Card title="profile">
          <dl className="stack" style={{ margin: 0, gap: 8 }}>
            <div><dt className="muted">Name</dt><dd style={{ margin: 0 }}>{user.displayName || '–'}</dd></div>
            <div><dt className="muted">Email</dt><dd style={{ margin: 0 }}>{user.email} <Badge tone={user.emailVerified ? 'ok' : 'warn'}>{user.emailVerified ? 'confirmed' : 'unconfirmed'}</Badge></dd></div>
            <div><dt className="muted">Roles</dt><dd className="row wrap" style={{ margin: 0 }}>{user.roles.map((r) => <Badge key={r} tone="info">{r}</Badge>)}</dd></div>
            <div><dt className="muted">Permissions</dt><dd className="row wrap" style={{ margin: 0 }}>{user.permissions.map((p) => <Badge key={p}>{p}</Badge>)}</dd></div>
          </dl>
        </Card>
        <Card title="sessions">
          <p className="muted" style={{ marginBottom: 12 }}>Signing out everywhere ends every session on every device, including this one.</p>
          <div className="row wrap">
            <Button icon={LogOut} onClick={async () => { await logout(); navigate('/login'); }}>Sign out</Button>
            <Button variant="danger" onClick={() => setConfirm(true)}>Sign out everywhere</Button>
          </div>
        </Card>
      </div>
      <ConfirmationDialog open={confirm} danger busy={busy} title="Sign out everywhere?" confirmLabel="Sign out everywhere"
        message="All refresh tokens are revoked and tokens already issued stop working." onConfirm={all} onCancel={() => setConfirm(false)} />
    </>
  );
}
