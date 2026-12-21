export const fmtDate = (v) => (v ? new Date(v).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '–');

export const shortId = (id) => (id ? String(id).slice(0, 8) : '');

/** Maps the free-text priority / risk labels coming from the services to a badge tone. */
export function toneOf(label) {
  const v = String(label || '').toLowerCase();
  if (/crit|severe/.test(v)) return 'danger';
  if (/high/.test(v)) return 'warn';
  if (/med|moder/.test(v)) return 'info';
  if (/low|none|minimal/.test(v)) return 'ok';
  return 'neutral';
}
