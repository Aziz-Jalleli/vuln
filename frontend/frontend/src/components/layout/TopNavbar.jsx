import { useNavigate } from 'react-router-dom';
import { LogOut, Menu, UserRound } from 'lucide-react';
import { useAuth } from '../../store/authStore';
import { Dropdown, IconButton } from '../ui';
import Breadcrumbs from './Breadcrumbs';
import { notify } from '../../utils/notify';

export default function TopNavbar({ onMenu }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const signOut = async () => {
    await logout();
    notify.info('Signed out.');
    navigate('/login');
  };
  return (
    <header className="topbar">
      <span className="menu-btn"><IconButton icon={Menu} label="Open menu" onClick={onMenu} /></span>
      <Breadcrumbs />
      <div className="right">
        <Dropdown trigger={<><UserRound size={16} /><span className="mono">{user?.displayName || user?.email}</span></>}>
          <div className="item dim mono" style={{ cursor: 'default' }}>{user?.email}</div>
          <button onClick={() => navigate('/account')}><UserRound size={15} />Account</button>
          <button onClick={signOut}><LogOut size={15} />Sign out</button>
        </Dropdown>
      </div>
    </header>
  );
}
