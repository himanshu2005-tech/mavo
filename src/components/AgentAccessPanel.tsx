import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { groupedAccess, plainAccess } from '../lib/plainAccess';
import { useAppStore } from '../store/app';
import type { CrewInstance } from '../types';
import { ActionAccessEditor, type ActionRule } from './ActionAccessEditor';
import { triggerLine } from './CrewCard';
import '../agent-access.css';

type Policy = Awaited<ReturnType<typeof api.actionPolicies>>['actions'][number];

export function permissionSummary(policy: Policy) {
  if (!policy.rule.enabled || policy.authorized === false) return 'Not allowed';
  if (!policy.available) return 'Connection needed';
  if (policy.confirmation === 'mandatory') return 'Confirmation required';
  if (policy.confirmation === 'first_runs') return 'First-run confirmation';
  return policy.rule.ask ? 'Ask every time' : 'Uses saved access';
}

/** Uses the existing authoritative action policies. No switches manufactured from model text. */
export function AgentAccessPanel({ crew, onSettings }: { crew: CrewInstance; onSettings: () => void }) {
  const [policies, setPolicies] = useState<Policy[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const epoch = useAppStore(s => s.workspaceEpoch);
  useEffect(() => {
    let live = true;
    setPolicies(null); setError(null);
    void api.actionPolicies(crew.id, true).then(result => { if (live) setPolicies(result.actions); })
      .catch(e => { if (live) setError(e instanceof Error ? e.message : 'Could not load access.'); });
    return () => { live = false; };
  }, [crew.id, epoch, reload]);
  const requested = new Set([
    ...(crew.configuration_plan?.draft?.requested_actions ?? []).map(a => a.operation),
    ...(crew.agents ?? []).flatMap(a => a.definition.actions ?? []),
    ...crew.permissions.filter(p => p.startsWith('action:')).map(p => p.slice(7)),
  ]);
  const relevant = (policies ?? []).filter(p => requested.has(p.operation) || (!requested.size && p.authorized && p.rule.enabled && !p.read_only));
  // Every news feed is one "Read Mavo News" line: one line per feed listed it fourteen times.
  const resources = groupedAccess(crew.permissions.filter(p => !p.startsWith('action:') && p !== 'model:invoke'));
  return <section className="agent-access-panel" aria-label="Agent setup and access">
    <section><h4>Purpose</h4><p className="agent-purpose">{crew.responsibilities}</p><p className="agent-schedule">{triggerLine(crew)}</p></section>
    <section><div className="agent-access-heading"><h4>Resources</h4><button className="btn-quiet" onClick={onSettings}>Edit</button></div>
      {resources.length ? <ul>{resources.map(p => <li key={p}>{plainAccess(p)}</li>)}</ul> : <p>No resource access granted.</p>}
    </section>
    <section><h4>Actions & confirmation</h4><p className="agent-access-help">Access decides what it can do. Confirmation decides when it must ask you.</p>
      {error && <p role="alert">{error} <button onClick={() => setReload(n => n + 1)}>Retry</button></p>}
      {!policies && !error && <p role="status">Loading saved permissions…</p>}
      {policies && !relevant.length && <p>No actions configured. <button className="btn-quiet" onClick={onSettings}>Edit access</button></p>}
      {relevant.map(policy => <ActionSetting key={`${policy.operation}:${reload}`} policy={policy} crewId={crew.id} onSaved={() => setReload(n => n + 1)} onSetup={onSettings} />)}
      <p className="agent-access-help">Safety checks and account consent still apply. Saving access may stop current work; use Run now afterward.</p>
    </section>
  </section>;
}

function ActionSetting({ policy, crewId, onSaved, onSetup }: { policy: Policy; crewId: string; onSaved: () => void; onSetup:()=>void }) {
  const [rule, setRule] = useState<ActionRule>(policy.rule);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  async function save() {
    setBusy(true); setError(null);
    const epoch=useAppStore.getState().workspaceEpoch;
    try { await api.saveActionPolicy(policy.operation, rule, crewId);
      if(epoch!==useAppStore.getState().workspaceEpoch)return;
      onSaved(); const all=await api.crew();
      if(epoch===useAppStore.getState().workspaceEpoch)useAppStore.getState().setCrew(all);
    }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not save access.'); }
    finally { setBusy(false); }
  }
  return <details className="agent-action-setting"><summary><span>{policy.label}</span><small>{permissionSummary(policy)}</small></summary>
    <fieldset disabled={busy}>
      {(!policy.available||policy.authorized===false)&&<p className="agent-access-help">This also needs connected resource access. <button className="btn-quiet" onClick={onSetup}>Review resource access</button></p>}
      <ActionAccessEditor operation={policy.operation} value={rule} onChange={setRule} canAsk={policy.read_only===false && policy.confirmation !== 'mandatory'} />
      {policy.confirmation === 'mandatory' && <p className="agent-access-help">This action always requires confirmation.</p>}
      {policy.confirmation === 'first_runs' && <p className="agent-access-help">Initial changes require confirmation because first-run checks are enabled.</p>}
      <button className="btn-secondary" onClick={() => void save()} disabled={busy}>{busy ? 'Saving…' : 'Save permission'}</button>
    </fieldset>{error && <p role="alert">{error}</p>}
  </details>;
}
