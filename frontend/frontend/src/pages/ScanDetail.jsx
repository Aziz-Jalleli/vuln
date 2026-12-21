import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Network, RefreshCw, Trash2 } from 'lucide-react';
import { scanService } from '../services/scanService';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Button, Card, ConfirmationDialog, DataTable, EmptyState, ErrorState, Modal, ProgressBar, Skeleton, StatusIndicator, Tabs } from '../components/ui';
import { fmtDate, toneOf } from '../utils/format';
import { notify } from '../utils/notify';
import { useAuth, usePermission } from '../store/authStore';

const DataFlowAnimation = lazy(() => import('../components/animations/DataFlowAnimation'));

export default function ScanDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const canGraph = usePermission('graph:read');
  const [scan, setScan] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('vulns');
  const [selected, setSelected] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const last = useRef(null);
  useDocumentTitle(scan ? `Scan ${scan.filename}` : 'Scan');

  const load = useCallback(async () => {
    try {
      const s = await scanService.get(id);
      setScan(s); setError(null);
      if (last.current && last.current !== s.status) {
        if (s.status === 'COMPLETED') notify.success('Scan completed successfully.');
        if (s.status === 'FAILED') notify.error(s.error || 'The scan failed.');
      }
      last.current = s.status;
      return s;
    } catch (e) { setError(e.userMessage); return null; }
  }, [id]);

  // Poll while the scan is queued or running.
  useEffect(() => {
    let timer;
    const tick = async () => {
      const s = await load();
      if (s && (s.status === 'QUEUED' || s.status === 'RUNNING')) timer = setTimeout(tick, 2500);
    };
    tick();
    return () => clearTimeout(timer);
  }, [load]);

  const depById = useMemo(() => new Map((scan?.dependencies || []).map((d) => [d.id, d])), [scan]);
  if (error && !scan) return <ErrorState message={error} onRetry={load} />;
  if (!scan) return <><PageHeader title="Loading scan…" /><Skeleton h={160} /></>;

  const running = scan.status === 'QUEUED' || scan.status === 'RUNNING';
  const canDelete = !running && scan.ownerId && String(scan.ownerId) === String(user?.id);
  const deleteScan = async () => {
    setDeleting(true);
    try { await scanService.delete(id); notify.success('Scan deleted.'); navigate('/projects'); }
    catch (e) { notify.error(e.userMessage || 'Could not delete this scan.'); setConfirmDelete(false); }
    finally { setDeleting(false); }
  };
  const sel = selected && { ...selected, dep: depById.get(selected.dependencyId) };
  return (
    <>
      <PageHeader path="~/scans" title={scan.filename} subtitle={scan.projectName}
        actions={<>
          <StatusIndicator status={scan.status} />
          <Button icon={RefreshCw} size="sm" onClick={load}>Refresh</Button>
          {canDelete && <Button variant="danger" icon={Trash2} size="sm" onClick={() => setConfirmDelete(true)}>Delete scan</Button>}
          {canGraph && scan.status === 'COMPLETED' && <Link className="btn" to={`/graph?scan=${id}`}><Network size={16} />Graph</Link>}
        </>} />
      {running && (
        <Card><div style={{ position: 'relative', height: 140 }}><Suspense fallback={null}><DataFlowAnimation /></Suspense></div><ProgressBar /><p className="muted" style={{ marginTop: 10 }}>The scan is {scan.status.toLowerCase()}. This page updates by itself.</p></Card>
      )}
      {scan.status === 'FAILED' && <div className="alert error" role="alert">{scan.error || 'The scan failed.'}</div>}
      {!running && (
        <div className="stack" style={{ gap: 18 }}>
          <div className="grid cols-3">
            <div className="stat"><div className="v">{scan.summary.dependencies}</div><div className="k">dependencies ({scan.summary.directDependencies} direct)</div></div>
            <div className="stat"><div className="v">{scan.summary.vulnerabilities}</div><div className="k">vulnerabilities</div></div>
            <div className="stat"><div className="v">{scan.summary.scoredVulnerabilities}</div><div className="k">scored by the risk model</div></div>
          </div>
          <Card flush>
            <Tabs value={tab} onChange={setTab} tabs={[
              { value: 'vulns', label: 'vulnerabilities', count: scan.vulnerabilities.length },
              { value: 'deps', label: 'dependencies', count: scan.dependencies.length },
              { value: 'warnings', label: 'warnings', count: scan.warnings.length },
            ]} />
            {tab === 'vulns' && (
              <DataTable rows={scan.vulnerabilities} rowKey={(r) => r.id} onRowClick={setSelected}
                empty={<EmptyState title="No known vulnerabilities">This does not prove the packages are safe: only the versions that were found were checked.</EmptyState>}
                columns={[
                  { key: 'vulnerabilityId', header: 'id', mono: true },
                  { key: 'pkg', header: 'package', render: (r) => { const d = depById.get(r.dependencyId); return d ? `${d.packageName}@${d.version}` : '–'; } },
                  { key: 'score', header: 'score', mono: true, render: (r) => r.score ?? <span className="dim">–</span> },
                  { key: 'priority', header: 'priority', render: (r) => (r.priority ? <Badge tone={toneOf(r.priority)}>{r.priority}</Badge> : <span className="dim">–</span>) },
                  { key: 'summary', header: 'summary', render: (r) => r.vulnerability?.summary || r.warning || '–' },
                ]} />
            )}
            {tab === 'deps' && (
              <DataTable rows={scan.dependencies} rowKey={(r) => r.id}
                columns={[
                  { key: 'packageName', header: 'package', mono: true },
                  { key: 'version', header: 'version', mono: true },
                  { key: 'ecosystem', header: 'ecosystem' },
                  { key: 'direct', header: 'type', render: (r) => <Badge tone={r.direct ? 'info' : 'neutral'}>{r.direct ? 'direct' : 'transitive'}</Badge> },
                  { key: 'scope', header: 'scope' },
                  { key: 'maintenanceRisk', header: 'maintenance risk', render: (r) => (r.maintenanceRisk ? <Badge tone={toneOf(r.maintenanceRisk)}>{r.maintenanceRisk}</Badge> : <span className="dim">–</span>) },
                ]} />
            )}
            {tab === 'warnings' && (
              <div className="card-body stack">
                {scan.warnings.length ? scan.warnings.map((w, i) => <div key={i} className="alert warn">{w}</div>) : <p className="muted">The scan produced no warnings.</p>}
              </div>
            )}
          </Card>
        </div>
      )}
      <Modal open={!!sel} onClose={() => setSelected(null)} wide title={sel?.vulnerabilityId || ''}>
        {sel && (
          <div className="stack">
            <div className="row wrap">
              {sel.dep && <Badge tone="info">{sel.dep.packageName}@{sel.dep.version}</Badge>}
              {sel.priority && <Badge tone={toneOf(sel.priority)}>{sel.priority}</Badge>}
              {sel.score != null && <Badge>score {sel.score}</Badge>}
              {(sel.vulnerability?.aliases || []).map((a) => <Badge key={a}>{a}</Badge>)}
            </div>
            {sel.vulnerability?.summary && <h3>{sel.vulnerability.summary}</h3>}
            {sel.vulnerability?.details && <p className="muted" style={{ whiteSpace: 'pre-wrap' }}>{sel.vulnerability.details}</p>}
            {sel.warning && <div className="alert warn">{sel.warning}</div>}
            {sel.risk && (<><span className="label">risk model output</span><pre className="code">{JSON.stringify(sel.risk, null, 2)}</pre></>)}
            {sel.dep?.maintenanceRiskScores && (<><span className="label">maintenance risk scores</span><pre className="code">{JSON.stringify(sel.dep.maintenanceRiskScores, null, 2)}</pre></>)}
          </div>
        )}
      </Modal>
      <ConfirmationDialog open={confirmDelete} danger busy={deleting} title="Delete this scan?"
        message="This permanently removes the scan, its dependency list, and its vulnerability findings."
        confirmLabel="Delete scan" onConfirm={deleteScan} onCancel={() => setConfirmDelete(false)} />
      <p className="dim mono" style={{ marginTop: 16 }}>started {fmtDate(scan.createdAt)} · finished {fmtDate(scan.completedAt)}</p>
    </>
  );
}
