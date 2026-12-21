import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import ThreeDScene from './ThreeDScene';

const NODES = [[-3, 0, 0], [0, 0, 0], [3, 0, 0]];

function Flow() {
  const pulses = useRef([]);
  const rings = useRef([]);
  useFrame(({ clock }) => {
    const time = clock.elapsedTime;
    pulses.current.forEach((m, i) => {
      if (!m) return;
      const t = (time * 0.32 + i * 0.25) % 1;
      m.position.x = -3 + t * 6;
      m.position.y = Math.sin(t * Math.PI * 2 + i) * 0.15;
    });
    rings.current.forEach((ring, i) => {
      if (!ring) return;
      const pulse = (time * 0.55 + i * 0.5) % 1;
      ring.scale.setScalar(0.35 + pulse * 1.05);
      ring.material.opacity = (1 - pulse) * 0.65;
    });
  });
  return (
    <>
      <mesh position={[0, 0, -0.25]}><ringGeometry args={[0.72, 0.75, 64]} /><meshBasicMaterial color="#3ddc97" transparent opacity={0.2} /></mesh>
      {rings.current.length < 2 && (rings.current = [null, null])}
      {rings.current.map((_, i) => <mesh key={`ring-${i}`} ref={(m) => { rings.current[i] = m; }} position={[0, 0, -0.2]}><ringGeometry args={[0.85, 0.89, 64]} /><meshBasicMaterial color="#3ddc97" transparent opacity={0.5} /></mesh>)}
      {NODES.map((p, i) => <group key={i} position={p}>
        <mesh><icosahedronGeometry args={[0.32, 1]} /><meshBasicMaterial color={i === 1 ? '#3ddc97' : '#4cc9f0'} wireframe /></mesh>
        <mesh><sphereGeometry args={[0.12, 16, 16]} /><meshBasicMaterial color={i === 1 ? '#3ddc97' : '#4cc9f0'} /></mesh>
      </group>)}
      {[0, 1, 2, 3].map((i) => (
        <mesh key={i} ref={(m) => { pulses.current[i] = m; }}><sphereGeometry args={[0.07, 8, 8]} /><meshBasicMaterial color="#3ddc97" /></mesh>
      ))}
    </>
  );
}

/** Shown while a scan is queued or running: data moving between the extractor, the vulnerability feed and the scorer. */
export default function DataFlowAnimation() {
  return <ThreeDScene className="scene" camera={{ position: [0, 1.5, 6], fov: 45 }}><Flow /></ThreeDScene>;
}
