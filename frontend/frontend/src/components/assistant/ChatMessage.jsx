import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy } from 'lucide-react';
import { Button } from '../ui';

function CodeBlock({ children }) {
  const [copied, setCopied] = useState(false);
  const text = String(children?.props?.children ?? '').replace(/\n$/, '');
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ }
  };
  return (
    <div className="codeblock">
      <Button size="sm" variant="ghost" icon={copied ? Check : Copy} onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>
      <pre className="code">{children}</pre>
    </div>
  );
}

export default function ChatMessage({ message }) {
  if (message.role !== 'bot') return <div className={`msg ${message.role}`} style={{ whiteSpace: 'pre-wrap' }}>{message.text}</div>;
  return (
    <div className="msg bot">
      <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: CodeBlock }}>{message.text}</ReactMarkdown></div>
      {message.sources?.length > 0 && (
        <div className="sources">
          {message.sources.map((s) => (
            <details className="source" key={`${s.sourceId}-${s.excerpt.slice(0, 20)}`}>
              <summary>[{s.sourceId}] {s.title} · {s.scope === 'project_context' ? 'selected project' : `${(s.similarity * 100).toFixed(0)}% match · ${s.scope || 'indexed source'}`}</summary>
              <p className="muted" style={{ marginTop: 6, whiteSpace: 'pre-wrap' }}>{s.excerpt}</p>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
