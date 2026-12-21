import { useEffect, useRef, useState } from 'react';
import { BookPlus, Bot, Send, Square, Trash2 } from 'lucide-react';
import { useAssistant } from '../store/assistantStore';
import { assistantService } from '../services/assistantService';
import { usePermission } from '../store/authStore';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import ChatMessage from '../components/assistant/ChatMessage';
import { Badge, Button, Card, Checkbox, EmptyState, Input, Modal, Select, TextArea } from '../components/ui';
import { notify } from '../utils/notify';
import { projectService } from '../services/projectService';
import { useAsync } from '../hooks/useAsync';

export default function Assistant() {
  useDocumentTitle('Assistant');
  const { messages, pending, model, ask, cancel, clear } = useAssistant();
  const canIngest = usePermission('rag:use');
  const canManage = usePermission('role:manage');
  const canReadProjects = usePermission('project:read');
  const projectQuery = useAsync(() => canReadProjects ? projectService.list() : Promise.resolve([]), [canReadProjects]);
  const projects = projectQuery.data || [];
  const [text, setText] = useState('');
  const [projectId, setProjectId] = useState('');
  const [ingestOpen, setIngestOpen] = useState(false);
  const [doc, setDoc] = useState({ sourceId: '', title: '', content: '', projectId: '', shared: false });
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages, pending]);

  const send = () => {
    const q = text.trim();
    if (!q || pending) return;
    setText('');
    ask(q, projectId || null);
  };
  const ingest = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await assistantService.ingest({ ...doc, projectId: doc.projectId || null, shared: canManage && doc.shared });
      notify.success(`Indexed ${r.chunksStored} chunk(s) for ${r.sourceId}.`);
      setIngestOpen(false); setDoc({ sourceId: '', title: '', content: '', projectId: '', shared: false });
    } catch (err) { notify.error(err.userMessage); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader path="~/assistant" title="Assistant" subtitle="Answers use your private knowledge, shared evidence, and—when selected—the latest completed scans for one project."
        actions={<>
          {model && <Badge tone="info">{model}</Badge>}
          {canIngest && <Button icon={BookPlus} onClick={() => setIngestOpen(true)}>Add knowledge</Button>}
          <Button icon={Trash2} variant="ghost" disabled={!messages.length} onClick={clear}>Clear</Button>
        </>} />
      <Card flush>
        <div className="chat">
          {canReadProjects && <div className="card-body" style={{ paddingBottom: 0, maxWidth: 420 }}><Select label="Project context" options={[{ value: '', label: 'My knowledge only' }, ...projects.map((p) => ({ value: p.id, label: p.name }))]} value={projectId} onChange={(e) => setProjectId(e.target.value)} hint="Selecting a project lets the assistant fetch its scans securely." /></div>}
          <div className="chat-log" aria-live="polite">
            {!messages.length && <EmptyState icon={Bot} title="Ask about your indexed evidence">For example: which findings should be fixed first, or what a vulnerability affects.</EmptyState>}
            {messages.map((m) => <ChatMessage key={m.id} message={m} />)}
            {pending && <div className="msg bot thinking" role="status" aria-label="The assistant is thinking"><span /><span /><span /></div>}
            <div ref={end} />
          </div>
          <div className="composer">
            <textarea className="textarea" rows={1} value={text} placeholder="Ask a question (Enter to send, Shift+Enter for a new line)" aria-label="Question" maxLength={2000}
              onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }} />
            {pending ? <Button icon={Square} onClick={cancel}>Stop</Button> : <Button variant="primary" icon={Send} onClick={send} disabled={!text.trim()}>Send</Button>}
          </div>
        </div>
      </Card>
      <Modal open={ingestOpen} onClose={() => setIngestOpen(false)} wide title="Add knowledge"
        footer={<><Button variant="ghost" onClick={() => setIngestOpen(false)}>Cancel</Button><Button variant="primary" loading={busy} type="submit" form="ingest">Index document</Button></>}>
        <form id="ingest" className="stack" onSubmit={ingest}>
          <Input label="Source id" required maxLength={200} value={doc.sourceId} onChange={(e) => setDoc({ ...doc, sourceId: e.target.value })} hint="Indexing the same id again replaces the earlier version." />
          <Input label="Title" required maxLength={300} value={doc.title} onChange={(e) => setDoc({ ...doc, title: e.target.value })} />
          <Select label="Knowledge scope" options={[{ value: '', label: 'Private to my account' }, ...projects.map((p) => ({ value: p.id, label: `Project: ${p.name}` }))]} value={doc.projectId} disabled={doc.shared} onChange={(e) => setDoc({ ...doc, projectId: e.target.value })} hint="Project knowledge is available when asking with that project selected." />
          {canManage && <Checkbox checked={doc.shared} onChange={(e) => setDoc({ ...doc, shared: e.target.checked, projectId: e.target.checked ? '' : doc.projectId })} label="Share this document with all users" />}
          <TextArea label="Content" required maxLength={100000} value={doc.content} onChange={(e) => setDoc({ ...doc, content: e.target.value })} />
        </form>
      </Modal>
    </>
  );
}
