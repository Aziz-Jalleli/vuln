import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import ThreeDScene from './ThreeDScene';

function Network({ count = 54 }) {
  const group = useRef();
  const { points, lines } = useMemo(() => {
    const pts = [];
    for (let i = 0; i < count; i++) {
      const y = 1 - (i / (count - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const th = i * 2.399963;
      const k = 1.7 + ((i * 37) % 10) / 22;
      pts.push(new THREE.Vector3(Math.cos(th) * r * k, y * k, Math.sin(th) * r * k));
    }
    const seg = [];
    for (let i = 0; i < count; i++) for (let j = i + 1; j < count; j++) if (pts[i].distanceTo(pts[j]) < 1.3) seg.push(pts[i], pts[j]);
    return { points: new Float32Array(pts.flatMap((p) => p.toArray())), lines: new Float32Array(seg.flatMap((p) => p.toArray())) };
  }, [count]);
  useFrame((_, dt) => { if (group.current) group.current.rotation.y += dt * 0.1; });
  return (
    <group ref={group} rotation={[0.35, 0, 0]}>
      <points>
        <bufferGeometry><bufferAttribute attach="attributes-position" args={[points, 3]} /></bufferGeometry>
        <pointsMaterial color="#3ddc97" size={0.07} sizeAttenuation />
      </points>
      <lineSegments>
        <bufferGeometry><bufferAttribute attach="attributes-position" args={[lines, 3]} /></bufferGeometry>
        <lineBasicMaterial color="#4cc9f0" transparent opacity={0.28} />
      </lineSegments>
    </group>
  );
}

export default function AnimatedNetwork() {
  return <ThreeDScene camera={{ position: [0, 0, 6.5], fov: 50 }}><Network /></ThreeDScene>;
}
