import { useEffect, useId, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Inbox, Loader2, Search, X, AlertTriangle } from 'lucide-react';

export function Button({ variant = 'default', size, icon: Icon, loading, children, className = '', ...rest }) {
  const cls = ['btn', variant !== 'default' && variant, size, className].filter(Boolean).join(' ');
  return (
    <button className={cls} disabled={loading || rest.disabled} {...rest}>
      {loading ? <Loader2 size={16} className="spin" /> : Icon && <Icon size={16} />}
      {children}
    </button>
  );
}

export function IconButton({ icon: Icon, label, variant = 'ghost', ...rest }) {
  return (
    <button className={`btn icon-btn ${variant}`} aria-label={label} data-tip={label} {...rest}>
      <Icon size={18} />
    </button>
  );
}

export function Input({ label, error, hint, className = '', ...rest }) {
  const id = useId();
  return (
    <div className="field">
      {label && <label htmlFor={id}>{label}</label>}
      <input id={id} className={`input ${className}`} aria-invalid={!!error} {...rest} />
      {hint && !error && <span className="hint">{hint}</span>}
      {error && <span className="error">{error}</span>}
    </div>
  );
}

export function TextArea({ label, hint, ...rest }) {
  const id = useId();
  return (
    <div className="field">
      {label && <label htmlFor={id}>{label}</label>}
      <textarea id={id} className="textarea" {...rest} />
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function Select({ label, options, hint, ...rest }) {
  const id = useId();
  return (
    <div className="field">
      {label && <label htmlFor={id}>{label}</label>}
      <select id={id} className="select" {...rest}>
        {options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o)).map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function Checkbox({ label, ...rest }) {
  return (
    <label className="check">
      <input type="checkbox" {...rest} />
      <span>{label}</span>
    </label>
  );
}

export function SearchBar({ value, onChange, placeholder = 'Search' }) {
  return (
    <div className="search">
      <Search size={16} />
      <input className="input" type="search" value={value} placeholder={placeholder} aria-label={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

export const Badge = ({ tone = 'neutral', children }) => <span className={`badge ${tone}`}>{children}</span>;

export function Card({ title, actions, children, flush }) {
  return (
    <section className="card">
      {(title || actions) && (
        <header className="card-head">
          {title && <h3>{title}</h3>}
          {actions && <div className="right row">{actions}</div>}
        </header>
      )}
      {flush ? children : <div className="card-body">{children}</div>}
    </section>
  );
}

export function Modal({ open, onClose, title, children, footer, wide }) {
  const ref = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  useEffect(() => {
    if (!open) return undefined;
    const previouslyFocused = document.activeElement;
    const onKey = (e) => e.key === 'Escape' && onCloseRef.current();
    document.addEventListener('keydown', onKey);
    ref.current?.focus();
    return () => {
      document.removeEventListener('keydown', onKey);
      if (previouslyFocused instanceof HTMLElement && document.contains(previouslyFocused)) previouslyFocused.focus();
    };
  }, [open]);
  if (!open) return null;
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div className="modal-head"><h3 className="grow">{title}</h3><IconButton icon={X} label="Close" onClick={onClose} /></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmationDialog({ open, title, message, confirmLabel = 'Confirm', danger, busy, onConfirm, onCancel }) {
  return (
    <Modal open={open} onClose={onCancel} title={title}
      footer={<><Button variant="ghost" onClick={onCancel}>Cancel</Button><Button variant={danger ? 'danger' : 'primary'} loading={busy} onClick={onConfirm}>{confirmLabel}</Button></>}>
      <p className="muted">{message}</p>
    </Modal>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} className={`tab ${value === t.value ? 'active' : ''}`} onClick={() => onChange(t.value)}>
          {t.label}{t.count != null && <span className="dim"> {t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export const Skeleton = ({ h = 16, w = '100%' }) => <div className="skeleton" style={{ height: h, width: w }} />;

export function ProgressBar({ value }) {
  return (
    <div className={`progress ${value == null ? 'indeterminate' : ''}`} role="progressbar" aria-valuenow={value ?? undefined}>
      <i style={{ width: `${value ?? 35}%` }} />
    </div>
  );
}

const STATUS = { QUEUED: ['wait', 'queued'], RUNNING: ['run', 'running'], COMPLETED: ['ok', 'completed'], FAILED: ['fail', 'failed'] };
export function StatusIndicator({ status }) {
  const [cls, label] = STATUS[status] || ['', String(status || '').toLowerCase()];
  return <span className="row" style={{ gap: 7 }}><span className={`dot ${cls}`} /><span className="mono">{label}</span></span>;
}

export function EmptyState({ icon: Icon = Inbox, title, children, action }) {
  return (
    <div className="empty"><Icon size={32} /><h3>{title}</h3>{children && <p>{children}</p>}{action}</div>
  );
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="empty"><AlertTriangle size={32} /><h3>Something went wrong</h3><p>{message}</p>{onRetry && <Button onClick={onRetry}>Try again</Button>}</div>
  );
}

export function Pagination({ page, totalPages, onChange }) {
  return (
    <div className="pager">
      <span>page {page + 1} / {Math.max(totalPages, 1)}</span>
      <IconButton icon={ChevronLeft} label="Previous page" disabled={page <= 0} onClick={() => onChange(page - 1)} />
      <IconButton icon={ChevronRight} label="Next page" disabled={page + 1 >= totalPages} onClick={() => onChange(page + 1)} />
    </div>
  );
}

/** columns: [{ key, header, render?(row), mono? }] */
export function DataTable({ columns, rows, rowKey, onRowClick, loading, empty }) {
  if (loading) return <div className="card-body stack">{[0, 1, 2].map((i) => <Skeleton key={i} h={18} />)}</div>;
  if (!rows.length) return empty || <EmptyState title="Nothing here yet" />;
  return (
    <div className="table-wrap">
      <table className="table stack-sm">
        <thead><tr>{columns.map((c) => <th key={c.key}>{c.header}</th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className={onRowClick ? 'click' : ''} onClick={onRowClick && (() => onRowClick(row))}>
              {columns.map((c) => <td key={c.key} data-label={c.header} className={c.mono ? 'mono' : ''}>{c.render ? c.render(row) : row[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Dropdown({ trigger, children }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const off = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, []);
  return (
    <div className="dropdown" ref={ref}>
      <button className="btn ghost" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{trigger}</button>
      {open && <div className="dropdown-menu" role="menu" onClick={() => setOpen(false)}>{children}</div>}
    </div>
  );
}

export const Tooltip = ({ text, children }) => <span data-tip={text}>{children}</span>;
