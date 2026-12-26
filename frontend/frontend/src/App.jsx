import { useEffect } from 'react';
import { BrowserRouter, useNavigate } from 'react-router-dom';
import { Toaster } from 'sonner';
import AppRoutes from './routes/AppRoutes';
import ErrorBoundary from './components/common/ErrorBoundary';
import { useAuth } from './store/authStore';
import { notify } from './utils/notify';
import NeonCursor from './components/ui/NeonCursor';

function SessionWatcher() {
  const init = useAuth((s) => s.init);
  const reset = useAuth((s) => s.reset);
  const navigate = useNavigate();
  useEffect(() => { init(); }, [init]);
  useEffect(() => {
    const expired = () => { reset(); notify.warning('Your session has ended. Sign in again.'); navigate('/login'); };
    window.addEventListener('auth:expired', expired);
    return () => window.removeEventListener('auth:expired', expired);
  }, [reset, navigate]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <SessionWatcher />
      <NeonCursor />
      <ErrorBoundary><AppRoutes /></ErrorBoundary>
      <Toaster theme="dark" position="bottom-right" closeButton duration={4500} toastOptions={{ style: { fontFamily: 'var(--sans)' } }} />
    </BrowserRouter>
  );
}
