export default function PageHeader({ title, subtitle, path, actions }) {
  return (
    <header className="page-head">
      <div>
        {path && <div className="path">{path}</div>}
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div className="right row wrap">{actions}</div>}
    </header>
  );
}
