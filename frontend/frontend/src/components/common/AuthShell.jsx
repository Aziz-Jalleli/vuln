import { lazy, Suspense } from 'react';
import { Link } from 'react-router-dom';

const ParticleBackground = lazy(() => import('../animations/ParticleBackground'));

export default function AuthShell({ title, subtitle, children }) {
  return (
    <div className="auth-wrap">
      <div className="auth-side">
        <Suspense fallback={null}><ParticleBackground /></Suspense>
        <div className="txt">
          <Link to="/" className="brand" style={{ padding: 0, marginBottom: 12 }}><span className="caret">&gt;</span>vulnexus</Link>
          <p className="muted">Scan a manifest, see which dependencies are vulnerable, and ask the assistant what to fix first.</p>
        </div>
      </div>
      <div className="auth-main">
        <div className="auth-card stack">
          <div><h1>{title}</h1>{subtitle && <p className="muted" style={{ marginTop: 6 }}>{subtitle}</p>}</div>
          {children}
        </div>
      </div>
    </div>
  );
}
