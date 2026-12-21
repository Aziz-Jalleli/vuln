import { lazy, Suspense } from 'react';
import { Link } from 'react-router-dom';
import { Bot, Network, ScanSearch, ShieldAlert } from 'lucide-react';
import { useAuth } from '../store/authStore';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import TerminalAnimation from '../components/animations/TerminalAnimation';

const AnimatedNetwork = lazy(() => import('../components/animations/AnimatedNetwork'));

const FEATURES = [
  { icon: ScanSearch, title: 'Scan a manifest', text: 'Upload or paste a dependency manifest and get every versioned dependency, direct or not.' },
  { icon: ShieldAlert, title: 'Match known vulnerabilities', text: 'Versions are checked against OSV for npm and Maven, then ranked by a risk score and priority.' },
  { icon: Network, title: 'See the dependency graph', text: 'Explore how the project reaches each package, with vulnerable packages marked in red.' },
  { icon: Bot, title: 'Ask the assistant', text: 'Questions are answered from indexed evidence only, with the sources listed under each answer.' },
];

export default function Landing() {
  useDocumentTitle();
  const user = useAuth((s) => s.user);
  return (
    <>
      <section className="hero">
        <div className="hero-bg"><Suspense fallback={<div className="scene-fallback" />}><AnimatedNetwork /></Suspense></div>
        <nav className="pub-nav">
          <span className="brand" style={{ padding: 0 }}><span className="caret">&gt;</span>vulnexus</span>
          <span className="right row">
            {user ? <Link className="btn primary" to="/dashboard">Open dashboard</Link> : <><Link className="btn ghost" to="/login">Sign in</Link><Link className="btn primary" to="/register">Create account</Link></>}
          </span>
        </nav>
        <div className="hero-inner">
          <div>
            <h1>Find the dependencies that put your project at risk</h1>
            <p className="lede">Vulnexus reads your manifest, checks every package version against public vulnerability data, and tells you what to fix first.</p>
            <div className="row wrap">
              <Link className="btn primary" to={user ? '/scans/new' : '/register'}>{user ? 'Start a scan' : 'Create an account'}</Link>
              {!user && <Link className="btn" to="/login">Sign in</Link>}
            </div>
          </div>
          <TerminalAnimation />
        </div>
      </section>
      <section className="section">
        <h2>What you can do</h2>
        <div className="grid cols-2" style={{ marginTop: 20 }}>
          {FEATURES.map(({ icon: Icon, title, text }) => (
            <div className="card card-body stack" key={title} style={{ gap: 8 }}>
              <div className="row"><Icon size={18} color="var(--green)" /><h3>{title}</h3></div>
              <p className="muted">{text}</p>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
