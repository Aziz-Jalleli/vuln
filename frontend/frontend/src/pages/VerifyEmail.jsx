import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { authService } from '../services/authService';
import AuthShell from '../components/common/AuthShell';
import { Button, Input } from '../components/ui';
import { notify } from '../utils/notify';
import { useDocumentTitle } from '../hooks/useDocumentTitle';

export default function VerifyEmail() {
  useDocumentTitle('Confirm email');
  const token = useSearchParams()[0].get('token');
  const [state, setState] = useState({ status: token ? 'ready' : 'idle', message: '' });
  const [email, setEmail] = useState('');

  const confirm = async () => {
    if (!token || state.status === 'working') return;
    setState({ status: 'working', message: '' });
    try {
      const r = await authService.verifyEmail(token);
      setState({ status: 'ok', message: r.message });
    } catch (e) {
      setState({ status: 'error', message: e.userMessage });
    }
  };

  const resend = async (e) => {
    e.preventDefault();
    try { const r = await authService.resend(email); notify.success(r.message); } catch (err) { notify.error(err.userMessage); }
  };

  return (
    <AuthShell title={state.status === 'ok' ? 'Email confirmed' : 'Confirm your email'} subtitle={state.message || 'Request a new confirmation link.'}>
      {state.status === 'ok' && <Link className="btn primary" to="/login">Sign in</Link>}
      {state.status === 'ready' && (
        <div className="stack">
          <p>Click below to confirm that you own this email address.</p>
          <Button variant="primary" type="button" loading={state.status === 'working'} onClick={confirm}>Confirm email</Button>
        </div>
      )}
      {state.status === 'working' && <p role="status">Confirming your email…</p>}
      {state.status !== 'ok' && state.status !== 'ready' && state.status !== 'working' && (
        <form className="stack" onSubmit={resend}>
          {state.status === 'error' && <div className="alert error" role="alert">{state.message}</div>}
          <Input label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Button variant="primary" type="submit">Send a new link</Button>
        </form>
      )}
    </AuthShell>
  );
}
