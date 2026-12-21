import { NavLink } from 'react-router-dom';
import { LayoutDashboard, FolderGit2, ScanSearch, Network, ShieldAlert, Bot, Users, KeyRound, UserCog, BrainCircuit } from 'lucide-react';
import { useAuth } from '../../store/authStore';

const GROUPS = [
  { title: 'workspace', items: [
    { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { to: '/projects', label: 'Projects', icon: FolderGit2, perm: 'project:read' },
    { to: '/scans/new', label: 'New scan', icon: ScanSearch, perm: 'scan:create' },
    { to: '/graph', label: 'Dependency graph', icon: Network, perm: 'graph:read' },
    { to: '/vulnerabilities', label: 'Vulnerability lookup', icon: ShieldAlert, perm: 'vuln:read' },
    { to: '/assistant', label: 'Assistant', icon: Bot, perm: 'rag:use' },
  ] },
  { title: 'admin', items: [
    { to: '/admin/users', label: 'Users', icon: Users, perm: 'user:manage' },
    { to: '/admin/roles', label: 'Roles', icon: KeyRound, perm: 'role:manage' },
    { to: '/admin/model-ops', label: 'AI model operations', icon: BrainCircuit, perm: 'role:manage' },
  ] },
  { title: 'account', items: [{ to: '/account', label: 'Account', icon: UserCog }] },
];

export default function Sidebar({ open, onNavigate }) {
  const permissions = useAuth((s) => s.user?.permissions) || [];
  return (
    <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Main navigation">
      <NavLink to="/" className="brand" onClick={onNavigate}><span className="caret">&gt;</span>vulnexus</NavLink>
      {GROUPS.map((g) => {
        const items = g.items.filter((i) => !i.perm || permissions.includes(i.perm));
        if (!items.length) return null;
        return (
          <div key={g.title}>
            <div className="nav-group">{g.title}</div>
            {items.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === '/scans/new'} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`} onClick={onNavigate}>
                <Icon size={17} />{label}
              </NavLink>
            ))}
          </div>
        );
      })}
    </aside>
  );
}
