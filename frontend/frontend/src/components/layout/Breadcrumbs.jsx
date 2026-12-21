import { Link, useLocation } from 'react-router-dom';

export default function Breadcrumbs() {
  const parts = useLocation().pathname.split('/').filter(Boolean);
  let href = '';
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      <b>~</b>
      {parts.map((p, i) => {
        href += `/${p}`;
        const label = p.length > 20 ? `${p.slice(0, 8)}…` : p;
        return <span key={href}>/{i === parts.length - 1 ? <span style={{ color: 'var(--text)' }}>{label}</span> : <Link to={href}>{label}</Link>}</span>;
      })}
    </nav>
  );
}
