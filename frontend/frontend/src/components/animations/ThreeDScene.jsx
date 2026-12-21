import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { Canvas } from '@react-three/fiber';
import { hasWebGL } from '../../utils/webgl';
import { useReducedMotion } from '../../hooks/useReducedMotion';

/** Shared canvas wrapper: static fallback without WebGL, a single frame when the user prefers reduced motion. */
export default function ThreeDScene({ children, camera = { position: [0, 0, 6], fov: 50 }, className = 'scene', fallback }) {
  const reduced = useReducedMotion();
  const [contextLost, setContextLost] = useState(false);
  const removeListener = useRef(null);
  useEffect(() => () => removeListener.current?.(), []);
  const onCreated = useCallback(({ gl }) => {
    removeListener.current?.();
    const canvas = gl.domElement;
    const handleContextLost = (event) => {
      event.preventDefault();
      setContextLost(true);
    };
    canvas.addEventListener('webglcontextlost', handleContextLost);
    removeListener.current = () => canvas.removeEventListener('webglcontextlost', handleContextLost);
  }, []);
  if (contextLost || !hasWebGL()) return fallback ?? <div className="scene-fallback" aria-hidden="true" />;
  return (
    <div className={className} aria-hidden="true">
      <Canvas onCreated={onCreated} dpr={[1, 1.5]} camera={camera} frameloop={reduced ? 'demand' : 'always'} gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}>
        <Suspense fallback={null}>{children}</Suspense>
      </Canvas>
    </div>
  );
}
