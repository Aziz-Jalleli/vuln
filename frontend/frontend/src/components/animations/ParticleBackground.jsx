import { useMemo, useRef } from 'react';
import * as THREE from 'three';
import { Float, Line } from '@react-three/drei';
import { useFrame } from '@react-three/fiber';
import ThreeDScene from './ThreeDScene';
import { useReducedMotion } from '../../hooks/useReducedMotion';

function SecurityShield() {
  const shield = useMemo(() => {
    const shape = new THREE.Shape();
    shape.moveTo(0, 1.12);
    shape.lineTo(0.88, 0.74);
    shape.lineTo(0.76, -0.3);
    shape.quadraticCurveTo(0.6, -0.86, 0, -1.13);
    shape.quadraticCurveTo(-0.6, -0.86, -0.76, -0.3);
    shape.lineTo(-0.88, 0.74);
    shape.closePath();
    return new THREE.ExtrudeGeometry(shape, { depth: 0.16, bevelEnabled: true, bevelSegments: 3, steps: 1, bevelSize: 0.06, bevelThickness: 0.06 });
  }, []);
  const outline = useMemo(() => [
    [0, 1.14, 0.25], [0.9, 0.75, 0.25], [0.77, -0.3, 0.25], [0.58, -0.82, 0.25],
    [0, -1.14, 0.25], [-0.58, -0.82, 0.25], [-0.77, -0.3, 0.25], [-0.9, 0.75, 0.25], [0, 1.14, 0.25],
  ], []);
  return (
    <group>
      <mesh geometry={shield}>
        <meshPhysicalMaterial color="#10313c" emissive="#087b8a" emissiveIntensity={0.52} metalness={0.72} roughness={0.22} transparent opacity={0.88} />
      </mesh>
      <Line points={outline} color="#55e5e0" lineWidth={2} transparent opacity={0.95} />
      <Line points={[[-0.35, 0.2, 0.28], [-0.57, 0, 0.28], [-0.35, -0.2, 0.28]]} color="#72f0d0" lineWidth={3} />
      <Line points={[[-0.07, -0.3, 0.28], [0.08, 0.3, 0.28]]} color="#4cc9f0" lineWidth={3} />
      <Line points={[[0.35, 0.2, 0.28], [0.57, 0, 0.28], [0.35, -0.2, 0.28]]} color="#72f0d0" lineWidth={3} />
      <mesh position={[0.53, 0.63, 0.32]}>
        <sphereGeometry args={[0.095, 20, 20]} />
        <meshBasicMaterial color="#ff6370" toneMapped={false} />
      </mesh>
      <mesh position={[0.53, 0.63, 0.3]}>
        <sphereGeometry args={[0.17, 20, 20]} />
        <meshBasicMaterial color="#ff6370" transparent opacity={0.14} />
      </mesh>
    </group>
  );
}

function BackdropNetwork() {
  const orbit = useRef();
  const reduced = useReducedMotion();
  const signals = useMemo(() => Array.from({ length: 28 }, (_, i) => {
    const angle = (i / 28) * Math.PI * 2;
    const radius = 2.3 + ((i * 7) % 5) * 0.42;
    return { position: [Math.cos(angle) * radius, Math.sin(angle) * radius * 0.72, -0.35 - (i % 4) * 0.08], vulnerable: i % 7 === 0 };
  }), []);
  useFrame((_, delta) => {
    if (orbit.current && !reduced) orbit.current.rotation.z += delta * 0.045;
  });

  return (
    <>
      <ambientLight intensity={0.72} />
      <pointLight position={[0, 0, 4]} intensity={24} color="#35d9d0" distance={14} />
      <pointLight position={[-3, -2, 1]} intensity={10} color="#3ddc97" distance={10} />
      <group ref={orbit}>
        <mesh rotation={[0.18, 0.15, 0]}>
          <torusGeometry args={[2.55, 0.012, 8, 128]} />
          <meshBasicMaterial color="#36d6d0" transparent opacity={0.42} />
        </mesh>
        <mesh rotation={[0.8, 0.22, 0.25]}>
          <torusGeometry args={[3.15, 0.008, 8, 128]} />
          <meshBasicMaterial color="#3c7791" transparent opacity={0.3} />
        </mesh>
        <mesh rotation={[-0.55, -0.15, -0.18]}>
          <torusGeometry args={[3.65, 0.006, 8, 128]} />
          <meshBasicMaterial color="#ff6370" transparent opacity={0.2} />
        </mesh>
      </group>
      {signals.map((signal, index) => (
        <group key={index} position={signal.position}>
          <mesh>
            <sphereGeometry args={[signal.vulnerable ? 0.055 : 0.035, 14, 14]} />
            <meshBasicMaterial color={signal.vulnerable ? '#ff6370' : '#69dce7'} toneMapped={false} />
          </mesh>
          <mesh>
            <sphereGeometry args={[signal.vulnerable ? 0.12 : 0.075, 12, 12]} />
            <meshBasicMaterial color={signal.vulnerable ? '#ff6370' : '#4cc9f0'} transparent opacity={0.13} />
          </mesh>
        </group>
      ))}
      <Line points={[[-4.7, 1.3, -0.5], [-3.2, 1.3, -0.5], [-2.7, 0.8, -0.5], [-1.1, 0.8, -0.5]]} color="#3c8b9c" transparent opacity={0.42} lineWidth={1} />
      <Line points={[[1.05, -0.7, -0.5], [2.55, -0.7, -0.5], [3.05, -1.2, -0.5], [4.8, -1.2, -0.5]]} color="#3c8b9c" transparent opacity={0.42} lineWidth={1} />
      <Line points={[[-4.6, -1.5, -0.5], [-3.2, -1.5, -0.5], [-2.7, -1.05, -0.5], [-1.15, -1.05, -0.5]]} color="#78636f" transparent opacity={0.34} lineWidth={1} />
      <Float speed={reduced ? 0 : 0.55} rotationIntensity={reduced ? 0 : 0.025} floatIntensity={reduced ? 0 : 0.09}>
        <SecurityShield />
      </Float>
    </>
  );
}

export default function ParticleBackground() {
  return <ThreeDScene camera={{ position: [0, 0, 8.4], fov: 48 }}><BackdropNetwork /></ThreeDScene>;
}
