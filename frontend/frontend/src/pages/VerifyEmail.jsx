import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { authService } from '../services/authService';
import AuthShell from '../components/common/AuthShell';
import { Button, Input } from '../components/ui';
import LoadingScreen from '../components/common/LoadingScreen';
import { notify } from '../utils/notify';
import { useDocumentTitle } from '../hooks/useDocumentTitle';

export default function VerifyEmail() {
  useDocumentTitle('Confirm email');
  const token = useSearchParams()[0].get('token');
  const [state, setState] = useState({ status: token ? 'working' : 'idle', message: '' });
  const [email, setEmail] = useState('');
  const sent = useRef(false);

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true; // the token works once, so React's double effect in dev must not send it twice
    authService.verifyEmail(token)
      .then((r) => setState({ status: 'ok', message: r.message }))
      .catch((e) => setState({ status: 'error', message: e.userMessage }));
  }, [token]);

  const resend = async (e) => {
    e.preventDefault();
    try { const r = await authService.resend(email); notify.success(r.message); } catch (err) { notify.error(err.userMessage); }
  };

  if (state.status === 'working') return <LoadingScreen label="Confirming your email" />;
  return (
    <AuthShell title={state.status === 'ok' ? 'Email confirmed' : 'Confirm your email'} subtitle={state.message || 'Request a new confirmation link.'}>
      {state.status === 'ok' && <Link className="btn primary" to="/login">Sign in</Link>}
      {state.status !== 'ok' && (
        <form className="stack" onSubmit={resend}>
          {state.status === 'error' && <div className="alert error" role="alert">{state.message}</div>}
          <Input label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Button variant="primary" type="submit">Send a new link</Button>
        </form>
      )}
    </AuthShell>
  );
}
