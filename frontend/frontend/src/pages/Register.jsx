import { useState } from 'react';
import { Link } from 'react-router-dom';
import { UserPlus } from 'lucide-react';
import { authService } from '../services/authService';
import AuthShell from '../components/common/AuthShell';
import { Button, Input } from '../components/ui';
import { notify } from '../utils/notify';
import { useDocumentTitle } from '../hooks/useDocumentTitle';

export default function Register() {
  useDocumentTitle('Create account');
  const [form, setForm] = useState({ email: '', password: '', displayName: '' });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const r = await authService.register({ ...form, displayName: form.displayName || null });
      setDone(r.message);
      notify.success('Check your inbox to confirm your email address.');
    } catch (err) { setError(err.userMessage); } finally { setBusy(false); }
  };

  if (done) {
    return (
      <AuthShell title="Check your inbox" subtitle={done}>
        <p className="muted">The confirmation link is valid for 24 hours. Didn't get it? <Link to="/verify-email">Request a new one</Link>.</p>
        <Link className="btn" to="/login">Back to sign in</Link>
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Create account" subtitle="You will confirm your email address before the first sign-in.">
      <form className="stack" onSubmit={submit}>
        <Input label="Display name" autoComplete="name" maxLength={100} value={form.displayName} onChange={set('displayName')} />
        <Input label="Email" type="email" autoComplete="email" required maxLength={254} value={form.email} onChange={set('email')} />
        <Input label="Password" type="password" autoComplete="new-password" required minLength={10} maxLength={72} hint="10 to 72 characters" value={form.password} onChange={set('password')} />
        {error && <div className="alert error" role="alert">{error}</div>}
        <Button variant="primary" icon={UserPlus} loading={busy} type="submit">Create account</Button>
      </form>
      <p className="muted">Already registered? <Link to="/login">Sign in</Link></p>
    </AuthShell>
  );
}
