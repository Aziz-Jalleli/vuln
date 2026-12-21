import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FolderGit2, Plus } from 'lucide-react';
import { projectService } from '../services/projectService';
import { usePermission } from '../store/authStore';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Button, Card, DataTable, EmptyState, ErrorState, Input, Modal, SearchBar, TextArea } from '../components/ui';
import { fmtDate } from '../utils/format';
import { notify } from '../utils/notify';

export default function Projects() {
  useDocumentTitle('Projects');
  const navigate = useNavigate();
  const canCreate = usePermission('project:create');
  const { data, loading, error, reload } = useAsync(() => projectService.list(), []);
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: '', description: '' });
  const [busy, setBusy] = useState(false);

  const rows = useMemo(() => (data || []).filter((p) => p.name.toLowerCase().includes(query.toLowerCase())), [data, query]);

  const create = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const p = await projectService.create({ name: form.name, description: form.description || null });
      notify.success('Project created successfully.');
      setOpen(false); setForm({ name: '', description: '' });
      navigate(`/projects/${p.id}`);
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader path="~/projects" title="Projects" subtitle="Group scans of the same codebase to follow it over time."
        actions={canCreate && <Button variant="primary" icon={Plus} onClick={() => setOpen(true)}>New project</Button>} />
      {error ? <ErrorState message={error} onRetry={reload} /> : (
        <Card flush>
          <div className="card-body"><SearchBar value={query} onChange={setQuery} placeholder="Filter by name" /></div>
          <DataTable loading={loading} rows={rows} rowKey={(r) => r.id} onRowClick={(r) => navigate(`/projects/${r.id}`)}
            empty={<EmptyState icon={FolderGit2} title={query ? 'No project matches' : 'No projects yet'}>{query ? 'Try a different name.' : 'Create the first project to start scanning.'}</EmptyState>}
            columns={[
              { key: 'name', header: 'name' },
              { key: 'description', header: 'description', render: (r) => r.description || <span className="dim">–</span> },
              { key: 'createdAt', header: 'created', render: (r) => fmtDate(r.createdAt) },
            ]} />
        </Card>
      )}
      <Modal open={open} onClose={() => setOpen(false)} title="New project"
        footer={<><Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={busy} type="submit" form="new-project">Create project</Button></>}>
        <form id="new-project" className="stack" onSubmit={create}>
          <Input label="Name" required maxLength={120} value={form.name} onChange={(e) => setForm((current) => ({ ...current, name: e.target.value }))} />
          <TextArea label="Description" maxLength={500} value={form.description} onChange={(e) => setForm((current) => ({ ...current, description: e.target.value }))} />
        </form>
      </Modal>
    </>
  );
}
