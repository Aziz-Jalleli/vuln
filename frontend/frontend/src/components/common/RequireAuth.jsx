import { Navigate, useLocation } from 'react-router-dom';
import { ShieldOff } from 'lucide-react';
import { useAuth } from '../../store/authStore';
import LoadingScreen from './LoadingScreen';
import { EmptyState } from '../ui';

/** Redirects anonymous visitors to /login; with `permission`, shows a forbidden state instead of the page. */
export default function RequireAuth({ permission, children }) {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) return <LoadingScreen label="Restoring session" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  if (permission && !user.permissions.includes(permission)) {
    return <EmptyState icon={ShieldOff} title="You do not have access to this page">Ask an administrator for the <code>{permission}</code> permission.</EmptyState>;
  }
  return children;
}
