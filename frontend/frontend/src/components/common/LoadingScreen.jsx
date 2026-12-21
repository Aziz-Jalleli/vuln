import { Loader2 } from 'lucide-react';

export default function LoadingScreen({ label = 'Loading' }) {
  return (
    <div className="empty" style={{ minHeight: '60vh', justifyContent: 'center' }} role="status">
      <Loader2 className="spin" size={28} /><span className="mono muted">{label}…</span>
    </div>
  );
}
