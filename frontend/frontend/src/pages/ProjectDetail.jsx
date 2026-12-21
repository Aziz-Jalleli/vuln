import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Pencil, ScanSearch, Trash2 } from 'lucide-react';
import { projectService } from '../services/projectService';
import { scanService } from '../services/scanService';
import { useAuth } from '../store/authStore';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Button, Card, DataTable, EmptyState, ErrorState, Input, Modal, Skeleton, StatusIndicator, TextArea } from '../components/ui';
import { fmtDate } from '../utils/format';
import { notify } from '../utils/notify';

export default function ProjectDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const user = useAuth((state) => state.user);
  const { data, loading, error, reload } = useAsync(async () => {
    const [project, scans] = await Promise.all([projectService.get(id), projectService.scans(id)]);
    return { project, scans };
  }, [id]);
  const [editOpen, setEditOpen] = useState(false);
  const [deleteProjectOpen, setDeleteProjectOpen] = useState(false);
  const [deleteScanId, setDeleteScanId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ name: '', description: '' });
  useDocumentTitle(data?.project.name || 'Project');

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !data) return <><PageHeader title="Loading project…" /><Skeleton h={160} /></>;

  const { project, scans } = data;
  const isOwner = project.ownerId === user?.id;
  const canScan = isOwner && user?.permissions.includes('scan:create');
  const startEdit = () => { setForm({ name: project.name, description: project.description || '' }); setEditOpen(true); };

  const saveProject = async (event) => {
    event.preventDefault(); setBusy(true);
    try {
      await projectService.update(id, { name: form.name, description: form.description || null });
      notify.success('Project updated.'); setEditOpen(false); await reload();
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };
  const removeProject = async () => {
    setBusy(true);
    try {
      await projectService.delete(id); notify.success('Project and its scans deleted.'); navigate('/projects', { replace: true });
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };
  const removeScan = async () => {
    if (!deleteScanId) return;
    setBusy(true);
    try {
      await scanService.delete(deleteScanId); notify.success('Scan deleted.'); setDeleteScanId(null); await reload();
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader path="~/projects" title={project.name} subtitle={project.description || 'Project scan history'}
        actions={<>
          {canScan && <Link className="btn primary" to={`/scans/new?project=${id}`}><ScanSearch size={16} />Scan a manifest</Link>}
          {isOwner && <Button icon={Pencil} size="sm" onClick={startEdit}>Edit</Button>}
          {isOwner && <Button icon={Trash2} variant="danger" size="sm" onClick={() => setDeleteProjectOpen(true)}>Delete</Button>}
        </>} />
      <Card title="scan history" flush>
        <DataTable rows={scans} rowKey={(row) => row.scanId} onRowClick={(row) => navigate(`/scans/${row.scanId}`)}
          empty={<EmptyState icon={ScanSearch} title="No scans in this project">{canScan ? 'Scan a manifest to add the first result.' : 'Only the project owner can add scans.'}</EmptyState>}
          columns={[
            { key: 'filename', header: 'manifest', mono: true },
            { key: 'status', header: 'status', render: (row) => <StatusIndicator status={row.status} /> },
            { key: 'createdAt', header: 'started', render: (row) => fmtDate(row.createdAt) },
            { key: 'completedAt', header: 'finished', render: (row) => fmtDate(row.completedAt) },
            ...(isOwner ? [{ key: 'actions', header: '', render: (row) => <Button size="sm" variant="ghost" icon={Trash2} disabled={['QUEUED', 'RUNNING'].includes(row.status)} onClick={(event) => { event.stopPropagation(); setDeleteScanId(row.scanId); }}>Delete</Button> }] : []),
          ]} />
      </Card>

      <Modal open={editOpen} onClose={() => setEditOpen(false)} title="Edit project"
        footer={<><Button variant="ghost" onClick={() => setEditOpen(false)}>Cancel</Button><Button variant="primary" loading={busy} type="submit" form="edit-project">Save changes</Button></>}>
        <form id="edit-project" className="stack" onSubmit={saveProject}>
          <Input label="Project name" required maxLength={120} value={form.name} onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))} />
          <TextArea label="Description" maxLength={500} value={form.description} onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))} />
        </form>
      </Modal>
      <Modal open={deleteProjectOpen} onClose={() => setDeleteProjectOpen(false)} title="Delete project and scan history"
        footer={<><Button variant="ghost" onClick={() => setDeleteProjectOpen(false)}>Keep project</Button><Button variant="danger" loading={busy} onClick={removeProject}>Delete project</Button></>}>
        <p className="muted">This permanently deletes <strong>{project.name}</strong> and all {scans.length} scan records in it, including their dependency and vulnerability findings.</p>
      </Modal>
      <Modal open={!!deleteScanId} onClose={() => setDeleteScanId(null)} title="Delete scan"
        footer={<><Button variant="ghost" onClick={() => setDeleteScanId(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={removeScan}>Delete scan</Button></>}>
        <p className="muted">This permanently removes the selected scan and its dependency and vulnerability findings.</p>
      </Modal>
    </>
  );
}
