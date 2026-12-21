import { useCallback, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { LogIn } from 'lucide-react';
import { useAuth } from '../store/authStore';
import { authService } from '../services/authService';
import AuthShell from '../components/common/AuthShell';
import GoogleButton from '../components/common/GoogleButton';
import { Button, Input } from '../components/ui';
import { notify } from '../utils/notify';
import { useDocumentTitle } from '../hooks/useDocumentTitle';

export default function Login() {
  useDocumentTitle('Sign in');
  const { user, login, loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const from = useLocation().state?.from || '/dashboard';
  const [form, setForm] = useState({ email: '', password: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const onGoogle = useCallback(async (idToken) => {
    try { await loginWithGoogle(idToken); navigate(from, { replace: true }); } catch (e) { setError({ message: e.userMessage }); }
  }, [loginWithGoogle, navigate, from]);

  if (user) return <Navigate to={from} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await login(form);
      navigate(from, { replace: true });
    } catch (err) {
      setError({ message: err.userMessage, code: err.code_ });
    } finally { setBusy(false); }
  };
  const resend = async () => {
    try { await authService.resend(form.email); notify.success('If this account needs confirmation, a new email has been sent.'); } catch (e) { notify.error(e.userMessage); }
  };

  return (
    <AuthShell title="Sign in" subtitle="Use the account you registered with.">
      <form className="stack" onSubmit={submit}>
        <Input label="Email" type="email" autoComplete="email" required value={form.email} onChange={set('email')} />
        <Input label="Password" type="password" autoComplete="current-password" required value={form.password} onChange={set('password')} />
        {error && (
          <div className="alert error" role="alert">
            {error.message}
            {error.code === 'EMAIL_NOT_VERIFIED' && <div style={{ marginTop: 8 }}><Button size="sm" type="button" onClick={resend}>Send a new confirmation email</Button></div>}
          </div>
        )}
        <Button variant="primary" icon={LogIn} loading={busy} type="submit">Sign in</Button>
      </form>
      <GoogleButton onCredential={onGoogle} onError={(m) => setError({ message: m })} />
      <p className="muted">No account yet? <Link to="/register">Create one</Link></p>
    </AuthShell>
  );
}
