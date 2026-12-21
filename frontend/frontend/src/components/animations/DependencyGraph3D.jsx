import { useMemo, useState } from 'react';
import * as THREE from 'three';
import { Float, Html, OrbitControls, QuadraticBezierLine, Stars } from '@react-three/drei';
import ThreeDScene from './ThreeDScene';
import { GRAPH_COLORS } from '../../utils/graphColors';
import { useReducedMotion } from '../../hooks/useReducedMotion';

const MAX_RENDERED_NODES = 350;

function getColor(node, vulnerable) {
  if (vulnerable.has(node.id)) return GRAPH_COLORS.vulnerable;
  if (node.type === 'project' || node.relation === 'root') return GRAPH_COLORS.root;
  return GRAPH_COLORS[node.relation] || GRAPH_COLORS.unreachable;
}

function layoutNodes(nodes) {
  const ordered = [...nodes].sort((a, b) => {
    const rank = { root: 0, direct: 1, transitive: 2, unreachable: 3 };
    return (rank[a.relation] ?? 4) - (rank[b.relation] ?? 4) || a.name.localeCompare(b.name);
  });
  const visible = ordered.slice(0, MAX_RENDERED_NODES);
  const root = visible.find((node) => node.type === 'project' || node.relation === 'root');
  const layers = new Map();
  visible.filter((node) => node !== root).forEach((node) => {
    const layer = node.relation === 'direct' ? 1 : node.relation === 'transitive' ? 2 : 3;
    if (!layers.has(layer)) layers.set(layer, []);
    layers.get(layer).push(node);
  });

  const positions = new Map();
  if (root) positions.set(root.id, [0, 0, 0]);
  layers.forEach((items, layer) => {
    const radius = 3.25 + (layer - 1) * 2.35 + Math.min(items.length * 0.035, 2.5);
    items.forEach((node, index) => {
      const angle = (index / Math.max(items.length, 1)) * Math.PI * 2 + layer * 0.38;
      const lift = Math.sin(angle * 2) * 0.3;
      positions.set(node.id, [Math.cos(angle) * radius, lift, Math.sin(angle) * radius]);
    });
  });
  return { visible, positions, root, layers };
}

function PackageNode({ node, position, vulnerable, selected, onSelect, showLabel, reduced }) {
  const [hovered, setHovered] = useState(false);
  const isRoot = node.type === 'project' || node.relation === 'root';
  const color = getColor(node, vulnerable);
  const size = isRoot ? 0.55 : vulnerable.has(node.id) ? 0.34 : 0.27;
  const label = isRoot ? node.name : `${node.name}${node.version ? ` · ${node.version}` : ''}`;

  return (
    <group position={position}>
      {!isRoot && (
        <mesh rotation={[-Math.PI / 2, 0, 0]}>
          <torusGeometry args={[size * 1.7, 0.018, 8, 40]} />
          <meshBasicMaterial color={color} transparent opacity={vulnerable.has(node.id) ? 0.78 : 0.38} />
        </mesh>
      )}
      <Float speed={reduced ? 0 : (isRoot ? 0.8 : 1.25)} rotationIntensity={reduced ? 0 : 0.15} floatIntensity={reduced ? 0 : 0.12}>
        <mesh
          onClick={(event) => { event.stopPropagation(); onSelect(node); }}
          onPointerOver={(event) => { event.stopPropagation(); setHovered(true); document.body.style.cursor = 'pointer'; }}
          onPointerOut={() => { setHovered(false); document.body.style.cursor = 'default'; }}
          scale={hovered || selected ? 1.22 : 1}
        >
          {isRoot ? <icosahedronGeometry args={[size, 2]} /> : <sphereGeometry args={[size, 28, 28]} />}
          <meshStandardMaterial color={color} emissive={color} emissiveIntensity={hovered || selected ? 1.35 : 0.75}
            roughness={0.24} metalness={0.48} toneMapped={false} />
        </mesh>
      </Float>
      {isRoot && <mesh rotation={[Math.PI / 2.7, 0.3, 0]}>
        <torusGeometry args={[0.82, 0.018, 8, 80]} />
        <meshBasicMaterial color={color} transparent opacity={0.62} />
      </mesh>}
      {(showLabel || hovered || selected) && (
        <Html position={[0, size + 0.24, 0]} center distanceFactor={12} zIndexRange={[20, 0]}>
          <div className={`graph-node-label${vulnerable.has(node.id) ? ' is-vulnerable' : ''}${isRoot ? ' is-root' : ''}`}>
            <span className="graph-node-dot" />
            <span title={label}>{label}</span>
            {vulnerable.has(node.id) && <b>VULNERABLE</b>}
          </div>
        </Html>
      )}
    </group>
  );
}

function Orbit({ radius, color, opacity }) {
  return (
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.45, 0]}>
      <ringGeometry args={[radius - 0.008, radius + 0.008, 160]} />
      <meshBasicMaterial color={color} transparent opacity={opacity} side={THREE.DoubleSide} />
    </mesh>
  );
}

function Graph({ nodes, edges, vulnerable, onSelect, selectedId }) {
  const reduced = useReducedMotion();
  const layout = useMemo(() => layoutNodes(nodes), [nodes]);
  const visibleIds = useMemo(() => new Set(layout.visible.map((node) => node.id)), [layout.visible]);
  const visibleEdges = useMemo(() => edges.filter((edge) => visibleIds.has(edge.from) && visibleIds.has(edge.to)), [edges, visibleIds]);
  const maxLayer = Math.max(1, ...layout.layers.keys());
  const labelsForAll = layout.visible.length <= 36;

  return (
    <>
      <color attach="background" args={['#080d13']} />
      <fog attach="fog" args={['#080d13', 18, 42]} />
      <ambientLight intensity={0.75} />
      <pointLight position={[0, 8, 0]} intensity={28} color="#55d7ff" distance={35} />
      <pointLight position={[-8, 3, 4]} intensity={14} color="#64f0c1" distance={24} />
      <pointLight position={[8, 2, -6]} intensity={12} color="#ff6370" distance={24} />
      <Stars radius={48} depth={22} count={550} factor={2.2} saturation={0.2} fade speed={0.2} />
      {[1, 2, 3].slice(0, maxLayer).map((layer) => (
        <Orbit key={layer} radius={3.25 + (layer - 1) * 2.35} color={layer === 1 ? '#4cc9f0' : '#45647b'} opacity={layer === 1 ? 0.28 : 0.16} />
      ))}
      {visibleEdges.map((edge, index) => {
        const start = layout.positions.get(edge.from);
        const end = layout.positions.get(edge.to);
        if (!start || !end) return null;
        const color = vulnerable.has(edge.to) ? GRAPH_COLORS.vulnerable : GRAPH_COLORS.direct;
        const mid = [(start[0] + end[0]) / 2, 0.35 + ((index % 3) * 0.12), (start[2] + end[2]) / 2];
        return <QuadraticBezierLine key={`${edge.from}-${edge.to}-${index}`} start={start} end={end} mid={mid}
          color={color} transparent opacity={0.6} lineWidth={1.4} />;
      })}
      {layout.visible.map((node) => (
        <PackageNode key={node.id} node={node} position={layout.positions.get(node.id) || [0, 0, 0]}
          vulnerable={vulnerable} selected={selectedId === node.id} onSelect={onSelect}
          showLabel={node.type === 'project' || node.relation === 'direct' || labelsForAll} reduced={reduced} />
      ))}
      <OrbitControls enablePan enableDamping dampingFactor={0.08} minDistance={5} maxDistance={30}
        autoRotate={!reduced} autoRotateSpeed={0.24} target={[0, 0, 0]} />
    </>
  );
}

/** Interactive dependency map with readable package nodes, orbit layers, and vulnerability highlighting. */
export default function DependencyGraph3D({ nodes, edges, vulnerable }) {
  const [selected, setSelected] = useState(null);
  const layers = useMemo(() => ({
    direct: nodes.filter((node) => node.relation === 'direct').length,
    transitive: nodes.filter((node) => node.relation === 'transitive').length,
    unreachable: nodes.filter((node) => node.relation === 'unreachable').length,
  }), [nodes]);
  const maxDepth = Math.max(1, ...nodes.map((node) => node.depth ?? 0));
  const cameraDistance = Math.min(25, 9 + Math.max(maxDepth, 1) * 2.2);

  return (
    <div className="graph3d">
      <ThreeDScene className="scene" camera={{ position: [0, cameraDistance * 0.72, cameraDistance], fov: 48 }}>
        <Graph nodes={nodes} edges={edges} vulnerable={vulnerable} onSelect={setSelected} selectedId={selected?.id} />
      </ThreeDScene>
      <div className="graph-hud">
        <div className="graph-hud-title"><span className="graph-live-dot" />DEPENDENCY NETWORK</div>
        <div className="graph-hud-count"><strong>{nodes.filter((node) => node.type === 'dependency').length}</strong> packages <i /> <strong>{edges.length}</strong> links</div>
        <div className="graph-hud-layers"><span>{layers.direct} direct</span><span>{layers.transitive} transitive</span><span>{layers.unreachable} unlinked</span></div>
        <div className="graph-hud-help">drag to orbit · scroll to zoom · click a node</div>
      </div>
      {selected && (
        <div className="graph-selection">
          <button type="button" aria-label="Close package details" onClick={() => setSelected(null)}>×</button>
          <small>{selected.ecosystem || selected.relation || 'PROJECT'}{vulnerable.has(selected.id) ? ' · VULNERABLE' : ''}</small>
          <strong>{selected.name}</strong>
          {selected.version && <code>v{selected.version}</code>}
          <span>{selected.relation === 'root' ? 'scan root' : `${selected.relation || 'unlinked'} dependency · depth ${selected.depth ?? '—'}`}</span>
        </div>
      )}
      {nodes.length > MAX_RENDERED_NODES && <div className="graph-limit-note">Showing {MAX_RENDERED_NODES} of {nodes.length} nodes. Full package list is below.</div>}
    </div>
  );
}
