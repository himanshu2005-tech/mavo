import type { AdaptiveWorkflowState } from '../types';
import { WorkflowFlow, type FlowStep } from './WorkflowFlow';
import { ActionCorrection } from './ActionCorrection';

export function adaptiveSteps(state: AdaptiveWorkflowState): FlowStep[] {
  return state.steps.map(step => ({
    id: step.id, title: step.title, uses: step.depends_on,
    kind: /^(gmail|calendar|tasks)\.(search|get|thread|list_)/.test(step.tool) ? 'lookup'
      : step.tool === 'find_free_times' ? 'automation' : 'act',
    source: step.tool.split('.')[0], operation: step.tool,
    automation: step.tool === 'find_free_times' ? 'calendar.slots' : undefined,
  }));
}

/** A view of recorded intentions/results. No inference, execution or permission changes. */
export function AdaptiveWorkflow({state, running=false}: {state: AdaptiveWorkflowState; running?: boolean}) {
  const steps = adaptiveSteps(state);
  const revisions = state.events.filter(e => e.kind === 'replan');
  const corrections = state.events.filter(e => e.kind === 'action_corrected');
  if (!steps.length && !revisions.length && !corrections.length) return null;
  return <details className="setup-how adaptive-approach">
    <summary>{state.mode === 'agent' ? 'Run plan' : 'Task-only approach'} · {state.revision} {state.revision === 1 ? 'version' : 'versions'}</summary>
    <p className="text-xs text-zinc-400 mt-2">{state.mode === 'agent' ? "Plans from this role’s goal and adjusts to actual results. Your saved routine and access are unchanged." : 'Adapts to this task. Your saved routine and access are unchanged.'}</p>
    <WorkflowFlow steps={steps} done={state.steps.filter(s=>s.status==='done').map(s=>s.id)}
      active={running ? state.steps.find(s=>s.status==='running')?.id : null}
      refused={state.steps.find(s=>s.status==='blocked')?.id} />
    <p className="text-xs text-zinc-400">Outcome: {state.outcome.replaceAll('_',' ')}{state.verification === 'model_reported' ? ' · Reported by the model; not independent proof of the goal.' : state.verification === 'tool_receipts' ? ' · Action receipts recorded; review the result.' : ''}</p>
    {state.steps.some(step=>step.status==='proposed'||step.status==='previewed') && <p className="text-xs text-zinc-400">Proposed or previewed changes have not executed.</p>}
    {revisions.length > 0 && <details className="mt-3"><summary>Why the approach changed</summary><ol className="text-xs text-zinc-400 mt-2 space-y-2">{revisions.map((e,i)=><li key={i}>Version {e.revision}: {e.reason}</li>)}</ol></details>}
    {corrections.map((event, index) => <ActionCorrection key={index} correction={{
      reason: event.reason ?? 'Corrected after tool feedback.',
      before: event.before ?? {}, after: event.after ?? {}, resolved: true,
    }} />)}
  </details>;
}
