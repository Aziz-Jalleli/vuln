import { useEffect, useState } from 'react';

/** A lightweight animated cursor that stays out of the way of touch and reduced-motion users. */
export default function NeonCursor() {
  const [point, setPoint] = useState({ x: -100, y: -100 });
  const [active, setActive] = useState(false);
  const [pressed, setPressed] = useState(false);

  useEffect(() => {
    const finePointer = window.matchMedia('(pointer: fine)');
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (!finePointer.matches || reducedMotion.matches) return undefined;

    const move = (event) => {
      setPoint({ x: event.clientX, y: event.clientY });
      setActive(true);
    };
    const leave = () => setActive(false);
    const down = () => setPressed(true);
    const up = () => setPressed(false);

    window.addEventListener('pointermove', move, { passive: true });
    document.addEventListener('pointerleave', leave);
    window.addEventListener('pointerdown', down);
    window.addEventListener('pointerup', up);
    return () => {
      window.removeEventListener('pointermove', move);
      document.removeEventListener('pointerleave', leave);
      window.removeEventListener('pointerdown', down);
      window.removeEventListener('pointerup', up);
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      className={`neon-cursor${active ? ' is-visible' : ''}${pressed ? ' is-pressed' : ''}`}
      style={{ '--cursor-x': `${point.x}px`, '--cursor-y': `${point.y}px` }}
    >
      <span className="neon-cursor__ring" />
      <span className="neon-cursor__core" />
    </div>
  );
}
