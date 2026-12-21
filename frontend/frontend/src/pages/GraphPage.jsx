import { lazy, Suspense, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Network } from 'lucide-react';
import { graphService, scanToGraphRequest, depNodeId } from '../services/graphService';
import { projectService } from '../services/projectService';
import { scanService } from '../services/scanService';
import { usePermission } from '../store/authStore';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Card, DataTable, EmptyState, ErrorState, Select, Skeleton } from '../components/ui';
import { GRAPH_COLORS } from '../utils/graphColors';

const DependencyGraph3D = lazy(() => import('../components/animations/DependencyGraph3D'));

export default function GraphPage() {
  useDocumentTitle('Dependency graph');
  const [params, setParams] = useSearchParams();
  const scanId = params.get('scan') || '';
  const canProjects = usePermission('project:read');
  const [projectId, setProjectId] = useState('');
  const projects = useAsync(async () => (canProjects ? projectService.list() : []), []);
  const scans = useAsync(async () => (projectId ? (await projectService.scans(projectId)).filter((s) => s.status === 'COMPLETED') : []), [projectId]);

  const graph = useAsync(async () => {
    if (!scanId) return null;
    const scan = await scanService.get(scanId);
    if (scan.status !== 'COMPLETED') throw Object.assign(new Error('This scan has not completed yet.'), { userMessage: 'This scan has not completed yet.' });
    const result = await graphService.build(scanToGraphRequest(scan));
    const vulnerable = new Set(scan.vulnerabilities.map((v) => depNodeId({ id: v.dependencyId })));
    return { scan, result, vulnerable };
  }, [scanId]);

  const rows = useMemo(() => (graph.data?.result.nodes || []).filter((n) => n.type === 'dependency'), [graph.data]);
  const g = graph.data;
  return (
    <>
      <PageHeader path="~/graph" title="Dependency graph" subtitle="Pick a completed scan to see how the project reaches each package. Vulnerable packages are red." />
      <Card title="scan" >
        <div className="grid cols-2">
          <Select label="Project" value={projectId} onChange={(e) => setProjectId(e.target.value)}
            options={[{ value: '', label: canProjects ? 'Choose a project' : 'Not available' }, ...(projects.data || []).map((p) => ({ value: p.id, label: p.name }))]} />
          <Select label="Completed scan" value={scanId} onChange={(e) => setParams(e.target.value ? { scan: e.target.value } : {})}
            options={[{ value: '', label: 'Choose a scan' }, ...(scans.data || []).map((s) => ({ value: s.scanId, label: `${s.filename} · ${new Date(s.createdAt).toLocaleDateString()}` })),
              ...(scanId && !(scans.data || []).some((s) => s.scanId === scanId) ? [{ value: scanId, label: `${scanId.slice(0, 8)}…` }] : [])]} />
        </div>
      </Card>
      <div className="stack" style={{ marginTop: 18 }}>
        {!scanId && <EmptyState icon={Network} title="No scan selected">Choose a project and one of its completed scans.</EmptyState>}
        {scanId && graph.loading && <Skeleton h={460} />}
        {scanId && graph.error && <ErrorState message={graph.error} onRetry={graph.reload} />}
        {g && (
          <>
            {g.result.warnings.map((w) => <div key={w} className="alert warn">{w} Transitive links are not recorded by the scan yet, so packages that are not direct dependencies cannot be placed.</div>)}
            <Suspense fallback={<Skeleton h={460} />}><DependencyGraph3D nodes={g.result.nodes} edges={g.result.edges} vulnerable={g.vulnerable} /></Suspense>
            <div className="legend">
              {[['root', 'project'], ['direct', 'direct'], ['transitive', 'transitive'], ['unreachable', 'not reachable'], ['vulnerable', 'vulnerable']].map(([k, l]) => <span key={k}><i style={{ background: GRAPH_COLORS[k] }} />{l}</span>)}
            </div>
            <Card title="packages" flush>
              <DataTable rows={rows} rowKey={(r) => r.id}
                columns={[
                  { key: 'name', header: 'package', mono: true },
                  { key: 'version', header: 'version', mono: true },
                  { key: 'relation', header: 'relation', render: (r) => <Badge tone={r.relation === 'direct' ? 'info' : 'neutral'}>{r.relation}</Badge> },
                  { key: 'depth', header: 'depth', mono: true, render: (r) => r.depth ?? '–' },
                  { key: 'vuln', header: 'vulnerable', render: (r) => (g.vulnerable.has(r.id) ? <Badge tone="danger">yes</Badge> : <span className="dim">–</span>) },
                ]} />
            </Card>
          </>
        )}
      </div>
    </>
  );
}
