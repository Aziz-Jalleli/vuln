import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Upload } from 'lucide-react';
import { scanService } from '../services/scanService';
import { projectService } from '../services/projectService';
import { useAuth } from '../store/authStore';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Button, Card, Input, Select, Tabs, TextArea } from '../components/ui';
import { notify } from '../utils/notify';

export default function NewScan() {
  useDocumentTitle('New scan');
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const [params] = useSearchParams();
  const canListProjects = user.permissions.includes('project:read');
  const { data: projects } = useAsync(async () => (canListProjects ? (await projectService.list()).filter((p) => p.ownerId === user.id) : []), []);
  const [mode, setMode] = useState('upload');
  const [form, setForm] = useState({ projectId: params.get('project') || '', projectName: '', scope: 'production', filename: '', content: '' });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    if (mode === 'upload' && !file) { notify.warning('Choose a manifest file first.'); return; }
    setBusy(true);
    try {
      const job = mode === 'upload'
        ? await scanService.createFromFile({ file, ...form })
        : await scanService.createFromText(form);
      notify.success('Scan queued.');
      navigate(`/scans/${job.scanId}`);
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader path="~/scans/new" title="New scan" subtitle="Upload a dependency manifest, or paste its content. The scan runs in the background and the result page updates by itself." />
      <form className="stack" onSubmit={submit} style={{ maxWidth: 760 }}>
        <Card flush>
          <Tabs value={mode} onChange={setMode} tabs={[{ value: 'upload', label: 'upload file' }, { value: 'paste', label: 'paste content' }]} />
          <div className="card-body stack">
            {mode === 'upload' ? (
              <div className="field">
                <label htmlFor="manifest">Manifest file</label>
                <input id="manifest" className="input" type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                <span className="hint">The file name decides how it is read, so keep the original name (for example package.json or pom.xml).</span>
              </div>
            ) : (
              <>
                <Input label="File name" required maxLength={255} placeholder="package.json" value={form.filename} onChange={set('filename')} />
                <TextArea label="Content" required maxLength={2_000_000} value={form.content} onChange={set('content')} />
              </>
            )}
          </div>
        </Card>
        <Card title="options">
          <div className="grid cols-2">
            <Select label="Project" value={form.projectId} onChange={set('projectId')} hint="Only your own projects are listed."
              options={[{ value: '', label: 'No project' }, ...(projects || []).map((p) => ({ value: p.id, label: p.name }))]} />
            <Input label="Project name on the report" maxLength={200} value={form.projectName} onChange={set('projectName')} hint="Defaults to the project's name." />
            <Select label="Scope" value={form.scope} onChange={set('scope')} options={['production', 'development']} />
          </div>
        </Card>
        <div><Button variant="primary" icon={Upload} loading={busy} type="submit">Start scan</Button></div>
      </form>
    </>
  );
}
