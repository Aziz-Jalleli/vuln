import { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, Boxes, BrainCircuit, Check, CircleDot, Database, Github, Play, RefreshCw, Sparkles, Workflow } from 'lucide-react';
import { aiAdminService } from '../services/aiAdminService';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import PageHeader from '../components/layout/PageHeader';
import { Badge, Button, Card, ProgressBar, Select } from '../components/ui';
import { notify } from '../utils/notify';

const ecosystems = [{ value: 'npm', label: 'npm ecosystem' }, { value: 'maven', label: 'Maven ecosystem' }];
const steps = ['Collect source data', 'Build labeled dataset', 'Train candidate', 'Review evaluation'];
const macroF1 = (evaluation, modelVersion) => {
  const root = evaluation?.metrics || evaluation;
  const runs = root?.runs || {};
  const selectedRun = modelVersion && Object.entries(runs).find(([key]) => modelVersion.includes(key));
  const selected = selectedRun?.[1] || Object.values(runs).find((run) => run?.selected_model === 'xgboost') || Object.values(runs)[0];
  return selected?.diagnostic_holdout?.models?.xgboost?.macro_f1
    ?? selected?.validation?.models?.xgboost?.macro_f1
    ?? root?.temporal_test?.xgboost?.macro_f1
    ?? root?.diagnostic_holdout?.macro_f1
    ?? null;
};
const pct = (n) => n == null ? '—' : `${(Number(n) * 100).toFixed(1)}%`;

export default function AdminModelOps() {
  useDocumentTitle('AI model operations');
  const [ecosystem, setEcosystem] = useState('npm');
  const [limit, setLimit] = useState(1000);
  const [job, setJob] = useState(null);
  const [datasets, setDatasets] = useState([]);
  const [candidates, setCandidates] = useState([]);
  const [models, setModels] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled([aiAdminService.status(), aiAdminService.datasets(), aiAdminService.candidates()]);
    if (results[0].status === 'fulfilled') setJob(results[0].value);
    if (results[1].status === 'fulfilled') setDatasets(results[1].value);
    if (results[2].status === 'fulfilled') setCandidates(results[2].value);
    const failures = results.filter((r) => r.status === 'rejected');
    if (failures.length === results.length) setError(failures[0].reason.userMessage || 'Admin AI endpoints are unavailable.');
    else setError('');
  }, []);

  const refreshModels = useCallback(async () => {
    const [npm, maven] = await Promise.allSettled([
      Promise.all([aiAdminService.modelInfo('npm'), aiAdminService.evaluation('npm')]),
      Promise.all([aiAdminService.modelInfo('Maven'), aiAdminService.evaluation('Maven')]),
    ]);
    setModels({ npm: npm.status === 'fulfilled' ? { info: npm.value[0], evaluation: npm.value[1] } : null,
      maven: maven.status === 'fulfilled' ? { info: maven.value[0], evaluation: maven.value[1] } : null });
  }, []);

  useEffect(() => { refresh(); refreshModels(); }, [refresh, refreshModels]);
  useEffect(() => {
    if (job?.status !== 'running') return undefined;
    const timer = setInterval(refresh, 2500);
    return () => clearInterval(timer);
  }, [job?.status, refresh]);

  const selectedDataset = useMemo(() => datasets.find((d) => d.ecosystem === ecosystem), [datasets, ecosystem]);
  const runAction = async (action) => {
    setBusy(true);
    try { await action(); await refresh(); notify.success('Operation queued. Progress will appear below.'); }
    catch (e) { notify.error(e.userMessage || 'Could not start the operation.'); }
    finally { setBusy(false); }
  };

  const active = job?.status === 'running';
  const stage = job?.operation === 'collect' ? 0 : job?.operation === 'build-dataset' ? 1 : job?.operation === 'train-candidate' ? 2 : -1;
  const latestCandidate = candidates.find((c) => c.ecosystem === ecosystem);
  const currentModel = models[ecosystem];

  return <>
    <PageHeader path="~/admin/model-ops" title="AI model operations"
      subtitle="Collect ecosystem signals, build auditable datasets, and train isolated candidate models."
      actions={<Button icon={RefreshCw} size="sm" onClick={() => { refresh(); refreshModels(); }}>Refresh status</Button>} />

    <section className="card" style={{ overflow: 'hidden', borderColor: 'rgba(77, 225, 190, .28)', background: 'radial-gradient(ellipse at 90% 0%, rgba(51, 215, 183, .13), transparent 42%), var(--panel)' }}>
      <div className="card-body">
        <div className="row wrap" style={{ justifyContent: 'space-between', gap: 20 }}>
          <div className="row" style={{ alignItems: 'flex-start', gap: 14 }}>
            <div style={{ padding: 12, borderRadius: 14, background: 'rgba(52, 211, 153, .13)', color: '#4de1be' }}><BrainCircuit size={27} /></div>
            <div><Badge tone="info">MODEL LAB · ADMIN</Badge><h2 style={{ margin: '10px 0 4px' }}>From ecosystem signals to model candidates</h2><p className="muted" style={{ margin: 0 }}>Runs use the repository’s collectors and training pipeline. Production models stay untouched.</p></div>
          </div>
          <div className="row wrap">
            <div style={{ minWidth: 180 }}><Select label="Ecosystem" options={ecosystems} value={ecosystem} onChange={(e) => setEcosystem(e.target.value)} /></div>
            <div style={{ minWidth: 150 }}><label className="label" htmlFor="collect-limit">Package limit</label><input id="collect-limit" className="input" type="number" min="1" max="20000" value={limit} onChange={(e) => setLimit(Math.max(1, Math.min(20000, Number(e.target.value) || 1)))} /></div>
          </div>
        </div>
        <div className="grid cols-4" style={{ marginTop: 26 }}>
          {steps.map((s, i) => <div key={s} className="row" style={{ gap: 9, color: stage === i ? '#4de1be' : (stage > i || (job?.status === 'completed' && job?.operation === 'train-candidate' && i < 3) ? 'var(--text)' : 'var(--muted)') }}><span className="mono" style={{ fontSize: 12 }}>{String(i + 1).padStart(2, '0')}</span><span style={{ fontSize: 13 }}>{s}</span>{stage === i && active && <CircleDot size={13} className="spin" />}</div>)}
        </div>
      </div>
    </section>

    {error && <div className="alert warn" role="alert">{error} Check that the gateway and risk-prediction service are running, and that this account has <code>role:manage</code>.</div>}

    <div className="grid cols-3" style={{ marginTop: 18 }}>
      <Card title="01 / Collect data">
        <p className="muted">Fetch release histories and GitHub signals for the selected ecosystem. A GitHub token is needed for repository activity.</p>
        <Button variant="primary" icon={Github} disabled={busy || active} loading={busy && job?.operation === 'collect'} onClick={() => runAction(() => aiAdminService.collect(ecosystem, limit))}>Start collection</Button>
      </Card>
      <Card title="02 / Build dataset">
        <p className="muted">Create a new versioned dataset and inspect its splits. The builder refuses to overwrite existing datasets.</p>
        <Button variant="primary" icon={Database} disabled={busy || active} onClick={() => runAction(() => aiAdminService.buildDataset(ecosystem))}>Build dataset</Button>
      </Card>
      <Card title="03 / Train candidate">
        <p className="muted">Train with the newest available {ecosystem} dataset and save metrics/artifacts in the candidate registry.</p>
        <Button variant="primary" icon={Sparkles} disabled={busy || active || !selectedDataset} onClick={() => runAction(() => aiAdminService.trainCandidate(ecosystem, selectedDataset.dataset_id))}>Train candidate</Button>
        {!selectedDataset && <small className="hint">Build a dataset before starting training.</small>}
      </Card>
    </div>

    <div className="grid cols-2" style={{ marginTop: 18 }}>
      <Card title={<span className="row"><Activity size={16} /> Live job telemetry</span>} actions={job?.status && <Badge tone={job.status === 'failed' ? 'danger' : job.status === 'completed' ? 'ok' : 'info'}>{job.status}</Badge>}>
        {active ? <><div className="row wrap" style={{ justifyContent: 'space-between' }}><strong>{job.step || 'Working…'}</strong><span className="muted mono">{job.ecosystem?.toUpperCase()}</span></div><ProgressBar /><pre className="code" style={{ maxHeight: 220, overflow: 'auto', marginTop: 14 }}>{(job.log || []).slice(-30).join('') || 'Waiting for first output…'}</pre></>
          : job?.status === 'failed' ? <div className="stack"><div className="alert error">{job.error || 'The operation failed.'}</div><pre className="code" style={{ maxHeight: 200, overflow: 'auto' }}>{(job.log || []).slice(-20).join('')}</pre></div>
          : job?.status === 'completed' ? <div className="stack"><div className="row"><Check size={17} color="#4de1be" /><strong>{job.step}</strong></div><p className="muted">{job.dataset_id ? `Dataset created: ${job.dataset_id}` : job.candidate_id ? `Candidate saved: ${job.candidate_id}` : 'Data collection completed.'}</p><pre className="code" style={{ maxHeight: 140, overflow: 'auto' }}>{(job.log || []).slice(-12).join('')}</pre></div>
          : <div className="empty"><Workflow size={28} /><h3>Pipeline standing by</h3><p>Choose a step above to start an auditable background job.</p></div>}
      </Card>
      <Card title={<span className="row"><Boxes size={16} /> Model & dataset registry</span>}>
        <div className="stack">
          <div><span className="label">Serving model</span><div className="mono" style={{ overflowWrap: 'anywhere' }}>{currentModel?.info?.model_version || 'Unavailable'}</div><div className="muted">Diagnostic macro-F1: {pct(macroF1(currentModel?.evaluation, currentModel?.info?.model_version))}</div></div>
          <div><span className="label">Latest dataset</span><div className="mono">{selectedDataset?.dataset_id || 'No admin-built dataset yet'}</div>{selectedDataset && <small className="muted">Collected {selectedDataset.collected_at || 'date unavailable'} · train {selectedDataset.splits?.train?.rows ?? '—'} rows</small>}</div>
          <div><span className="label">Latest candidate</span><div className="mono">{latestCandidate?.candidate_id || 'No candidate trained yet'}</div>
            {latestCandidate?.models?.map((m) => <div key={m.profile} className="row wrap" style={{ justifyContent: 'space-between', marginTop: 5 }}><small>{m.profile}</small><small>validation {pct(m.validation_macro_f1)} · diagnostic {pct(m.diagnostic_holdout_macro_f1)}</small></div>)}
          </div>
          <small className="muted">Candidate results are experimental. Review dataset dates, split sizes, and evaluation before any separate production promotion.</small>
        </div>
      </Card>
    </div>

    <Card title="Recent candidates" style={{ marginTop: 18 }}>
      {candidates.filter((c) => c.ecosystem === ecosystem).length ? <div className="stack">{candidates.filter((c) => c.ecosystem === ecosystem).slice(0, 5).map((c) => <div key={c.candidate_id} className="row wrap" style={{ justifyContent: 'space-between', borderBottom: '1px solid var(--line)', padding: '8px 0' }}><div><div className="mono">{c.candidate_id}</div><small className="muted">{c.dataset_id} · {new Date(c.trained_at).toLocaleString()}</small></div><div>{c.models?.map((m) => <Badge key={m.profile} tone="info">{m.profile}: {pct(m.validation_macro_f1)}</Badge>)}</div></div>)}</div> : <p className="muted">No model candidates for this ecosystem yet.</p>}
    </Card>
  </>;
}
