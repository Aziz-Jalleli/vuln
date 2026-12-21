import { Route, Routes } from 'react-router-dom';
import AppLayout from '../components/layout/AppLayout';
import RequireAuth from '../components/common/RequireAuth';
import Landing from '../pages/Landing';
import Login from '../pages/Login';
import Register from '../pages/Register';
import VerifyEmail from '../pages/VerifyEmail';
import Dashboard from '../pages/Dashboard';
import Projects from '../pages/Projects';
import ProjectDetail from '../pages/ProjectDetail';
import NewScan from '../pages/NewScan';
import ScanDetail from '../pages/ScanDetail';
import GraphPage from '../pages/GraphPage';
import VulnerabilityLookup from '../pages/VulnerabilityLookup';
import Assistant from '../pages/Assistant';
import AdminUsers from '../pages/AdminUsers';
import AdminRoles from '../pages/AdminRoles';
import AdminModelOps from '../pages/AdminModelOps';
import Account from '../pages/Account';
import NotFound from '../pages/NotFound';

const guard = (element, permission) => <RequireAuth permission={permission}>{element}</RequireAuth>;

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route element={guard(<AppLayout />)}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/projects" element={guard(<Projects />, 'project:read')} />
        <Route path="/projects/:id" element={guard(<ProjectDetail />, 'project:read')} />
        <Route path="/scans/new" element={guard(<NewScan />, 'scan:create')} />
        <Route path="/scans/:id" element={guard(<ScanDetail />, 'scan:read')} />
        <Route path="/graph" element={guard(<GraphPage />, 'graph:read')} />
        <Route path="/vulnerabilities" element={guard(<VulnerabilityLookup />, 'vuln:read')} />
        <Route path="/assistant" element={guard(<Assistant />, 'rag:use')} />
        <Route path="/admin/users" element={guard(<AdminUsers />, 'user:manage')} />
        <Route path="/admin/roles" element={guard(<AdminRoles />, 'role:manage')} />
        <Route path="/admin/model-ops" element={guard(<AdminModelOps />, 'role:manage')} />
        <Route path="/account" element={<Account />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
