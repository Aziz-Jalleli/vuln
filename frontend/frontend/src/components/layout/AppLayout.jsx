import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';
import TopNavbar from './TopNavbar';
import Footer from './Footer';
import ErrorBoundary from '../common/ErrorBoundary';
import FloatingAssistant from '../assistant/FloatingAssistant';

export default function AppLayout() {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  return (
    <div className="app">
      <Sidebar open={open} onNavigate={() => setOpen(false)} />
      <div className={`scrim ${open ? 'open' : ''}`} onClick={() => setOpen(false)} />
      <div className="main">
        <TopNavbar onMenu={() => setOpen(true)} />
        <main className="content"><ErrorBoundary key={pathname}><Outlet /></ErrorBoundary></main>
        <Footer />
      </div>
      <FloatingAssistant />
    </div>
  );
}
