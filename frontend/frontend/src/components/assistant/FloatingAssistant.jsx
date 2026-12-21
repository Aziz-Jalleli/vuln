import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bot, ChevronDown, Maximize2, Send, Shield, Square, Trash2, X } from 'lucide-react';
import { usePermission } from '../../store/authStore';
import { useAssistant } from '../../store/assistantStore';
import { projectService } from '../../services/projectService';
import { useAsync } from '../../hooks/useAsync';
import ChatMessage from './ChatMessage';
import { Button, Select } from '../ui';

/** Persistent compact assistant available throughout authenticated application pages. */
export default function FloatingAssistant() {
  const allowed = usePermission('rag:use');
  const canReadProjects = usePermission('project:read');
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [projectId, setProjectId] = useState('');
  const { messages, pending, model, ask, cancel, clear } = useAssistant();
  const end = useRef(null);
  const projectQuery = useAsync(() => canReadProjects ? projectService.list() : Promise.resolve([]), [canReadProjects]);
  const projects = projectQuery.data || [];

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages, pending, open]);
  if (!allowed) return null;

  const send = () => {
    const question = text.trim();
    if (!question || pending) return;
    setText('');
    ask(question, projectId || null);
  };

  return <div className="assistant-widget">
    {open && <section className="assistant-panel" aria-label="Vulnexus assistant">
      <header className="assistant-panel-head">
        <div className="assistant-panel-brand"><span className="assistant-panel-icon"><Shield size={17} /></span><span><strong>Vulnexus assistant</strong><small>{model || 'Answers grounded in indexed evidence'}</small></span></div>
        <div className="assistant-panel-actions">
          <button type="button" className="assistant-icon-btn" aria-label="Clear conversation" title="Clear conversation" onClick={clear}><Trash2 size={16} /></button>
          <Link to="/assistant" className="assistant-icon-btn" aria-label="Open full assistant" title="Open full assistant"><Maximize2 size={16} /></Link>
          <button type="button" className="assistant-icon-btn" aria-label="Minimize assistant" onClick={() => setOpen(false)}><X size={17} /></button>
        </div>
      </header>
      {canReadProjects && <div className="assistant-panel-context"><Select label="Project context" options={[{ value: '', label: 'My knowledge only' }, ...projects.map((p) => ({ value: p.id, label: p.name }))]} value={projectId} onChange={(e) => setProjectId(e.target.value)} /></div>}
      <div className="assistant-panel-log" aria-live="polite">
        {!messages.length && <div className="assistant-welcome"><span><Shield size={21} /></span><strong>Security answers, with evidence.</strong><p>Ask about scan findings, vulnerable dependencies, or remediation priorities.</p><Link to="/assistant">Open the full assistant page →</Link></div>}
        {messages.map((message) => <ChatMessage key={message.id} message={message} />)}
        {pending && <div className="msg bot thinking" role="status" aria-label="The assistant is thinking"><span /><span /><span /></div>}
        <div ref={end} />
      </div>
      <div className="assistant-panel-compose">
        <textarea className="textarea" rows={1} aria-label="Ask the Vulnexus assistant" placeholder="Ask about your security findings…" maxLength={2000} value={text}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }} />
        {pending ? <Button icon={Square} aria-label="Stop response" onClick={cancel} /> : <Button variant="primary" icon={Send} aria-label="Send message" disabled={!text.trim()} onClick={send} />}
      </div>
      <footer className="assistant-panel-foot">Evidence-based · Project scoped when selected</footer>
    </section>}
    <button type="button" className={`assistant-launcher ${open ? 'is-open' : ''}`} aria-label={open ? 'Minimize assistant' : 'Open assistant'} aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      {open ? <ChevronDown size={23} /> : <><Bot size={23} /><span className="assistant-launcher-pulse" /></>}
    </button>
  </div>;
}
