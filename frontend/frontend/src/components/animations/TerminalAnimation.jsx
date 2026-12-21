import { useEffect, useState } from 'react';
import { useReducedMotion } from '../../hooks/useReducedMotion';

const LINES = [
  { p: true, t: 'vulnexus scan package.json' },
  { t: 'extracting dependencies' },
  { t: 'matching versions against OSV' },
  { t: 'scoring risk and maintenance' },
  { t: 'scan completed' },
];

export default function TerminalAnimation() {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(reduced ? LINES.length : 1);
  useEffect(() => {
    if (reduced) { setShown(LINES.length); return undefined; }
    const id = setInterval(() => setShown((n) => (n >= LINES.length + 3 ? 1 : n + 1)), 900);
    return () => clearInterval(id);
  }, [reduced]);
  return (
    <div className="term" aria-label="Example of a scan in the terminal">
      <div className="term-bar"><i /><i /><i /></div>
      <div className="term-body">
        {LINES.slice(0, Math.min(shown, LINES.length)).map((l, i, arr) => (
          <div key={l.t} className={l.p ? '' : 'o'}>
            {l.p ? <><span className="p">$ </span>{l.t}</> : `  ${l.t}`}
            {i === arr.length - 1 && <span className="c" />}
          </div>
        ))}
      </div>
    </div>
  );
}
