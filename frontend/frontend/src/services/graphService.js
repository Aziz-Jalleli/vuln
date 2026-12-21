import { http, data } from './http';

export const graphService = {
  build: (body) => data(http.post('/api/dependency-graphs/v1/graphs', body)),
};

/** Node id of a scan dependency in the graph (the purl can exceed the 500-character id limit, so the row id is used). */
export const depNodeId = (d) => `dep:${d.id}`;

/**
 * Turns a scan into a graph request. The scan only records whether a dependency is direct, so edges run from the
 * project root to each direct dependency; transitive packages come back as "unreachable" until the backend
 * records parent links.
 */
export function scanToGraphRequest(scan) {
  const rootId = `project:${scan.scanId}`;
  const nodes = [{ id: rootId, name: (scan.projectName || scan.filename).slice(0, 500), type: 'project' }];
  const edges = [];
  const byKey = new Map(scan.dependencies.map((d) => [`${d.ecosystem.toLowerCase()}|${d.packageName.toLowerCase()}|${d.version}`, d]));
  for (const d of scan.dependencies) {
    nodes.push({ id: depNodeId(d), name: d.packageName, version: d.version, ecosystem: d.ecosystem.slice(0, 20), type: 'dependency' });
    if (d.direct) edges.push({ from: rootId, to: depNodeId(d) });
    else if (d.parentKey) {
      const parent = byKey.get(d.parentKey);
      if (parent && parent.id !== d.id) edges.push({ from: depNodeId(parent), to: depNodeId(d) });
    }
  }
  return { projectName: (scan.projectName || scan.filename).slice(0, 200), rootId, nodes, edges };
}
