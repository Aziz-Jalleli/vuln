import { Link, useNavigate } from 'react-router-dom';
import { FolderGit2, Plus, ScanSearch } from 'lucide-react';
import { useAuth } from '../store/authStore';
import { projectService } from '../services/projectService';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Card, DataTable, EmptyState, ErrorState, Skeleton, StatusIndicator } from '../components/ui';
import { fmtDate } from '../utils/format';

export default function Dashboard() {
  useDocumentTitle('Dashboard');
  const user = useAuth((s) => s.user);
  const navigate = useNavigate();
  const can = (p) => user.permissions.includes(p);
  // There is no "all my scans" endpoint, so recent scans come from the newest projects.
  const { data, loading, error, reload } = useAsync(async () => {
    if (!can('project:read')) return { projects: [], scans: [] };
    const projects = await projectService.list();
    const lists = await Promise.all(projects.slice(0, 5).map((p) => projectService.scans(p.id).then((s) => s.map((x) => ({ ...x, project: p.name })))));
    const scans = lists.flat().sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt)).slice(0, 8);
    return { projects, scans };
  }, []);

  const scans = data?.scans || [];
  return (
    <>
      <PageHeader path="~/dashboard" title={`Welcome, ${user.displayName || user.email}`}
        actions={<>
          {can('project:create') && <Link className="btn" to="/projects"><Plus size={16} />New project</Link>}
          {can('scan:create') && <Link className="btn primary" to="/scans/new"><ScanSearch size={16} />New scan</Link>}
        </>} />
      {error ? <ErrorState message={error} onRetry={reload} /> : (
        <div className="stack" style={{ gap: 20 }}>
          <div className="grid cols-3">
            <div className="stat"><div className="v">{loading ? <Skeleton h={30} w={50} /> : data.projects.length}</div><div className="k">projects</div></div>
            <div className="stat"><div className="v">{loading ? <Skeleton h={30} w={50} /> : scans.filter((s) => s.status === 'COMPLETED').length}</div><div className="k">completed scans (recent)</div></div>
            <div className="stat"><div className="v">{loading ? <Skeleton h={30} w={50} /> : scans.filter((s) => s.status === 'FAILED').length}</div><div className="k">failed scans (recent)</div></div>
          </div>
          <Card title="recent scans" flush>
            <DataTable loading={loading} rows={scans} rowKey={(r) => r.scanId} onRowClick={(r) => navigate(`/scans/${r.scanId}`)}
              empty={<EmptyState icon={FolderGit2} title="No scans yet">Create a project and scan its manifest to see results here.</EmptyState>}
              columns={[
                { key: 'project', header: 'project' },
                { key: 'filename', header: 'manifest', mono: true },
                { key: 'status', header: 'status', render: (r) => <StatusIndicator status={r.status} /> },
                { key: 'createdAt', header: 'started', render: (r) => fmtDate(r.createdAt) },
              ]} />
          </Card>
          <Card title="your permissions">
            <div className="row wrap">{user.permissions.map((p) => <Badge key={p} tone="info">{p}</Badge>)}</div>
          </Card>
        </div>
      )}
    </>
  );
}
