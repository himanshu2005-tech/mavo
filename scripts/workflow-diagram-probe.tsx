// Real WorkflowFlow, deterministic presentation fixtures. No API or provider calls.
import { createRoot, type Root } from 'react-dom/client';
import { WorkflowFlow, type FlowStep } from '../src/components/WorkflowFlow';
import { AdaptiveWorkflow } from '../src/components/AdaptiveWorkflow';
import { GlassBackdrop } from '../src/components/GlassBackdrop';
import { MotionProvider } from '../src/components/MotionProvider';
import { applyTheme } from '../src/lib/theme';
import { setMotionPreferences, startMotionPreferences } from '../src/lib/motionPreferences';
import { setMaterial, startMaterialPreferences } from '../src/lib/materialPreferences';

let root: Root | undefined;
const steps: FlowStep[] = [
  { id: 'mail', kind: 'read', source: 'gmail', new_only: true },
  { id: 'tasks', kind: 'read', source: 'tasks' },
  { id: 'calendar', kind: 'read', source: 'calendar' },
  { id: 'choose', kind: 'automation', automation: 'agent.desk', uses: ['mail', 'calendar', 'tasks'] },
];
export function mount({ width = 420, theme = 'dark', state = 'preview', many = false, solid = false, folded = false, adaptive = false, correction = false }: {
  width?: number; theme?: 'dark' | 'light'; state?: 'preview' | 'working' | 'blocked'; many?: boolean; solid?: boolean; folded?: boolean; adaptive?: boolean; correction?: boolean;
} = {}) {
  root?.unmount();
  document.querySelector('#workflow-probe')?.remove();
  applyTheme(theme); startMaterialPreferences(); setMaterial(solid ? 'solid' : 'glass');
  startMotionPreferences(); setMotionPreferences({mode: 'subtle'});
  const host = document.createElement('div'); host.id = 'workflow-probe'; host.className = 'app-shell';
  host.style.cssText = 'position:fixed;inset:0;overflow:auto;z-index:9999;background:var(--background);';
  document.body.append(host);
  root = createRoot(host);
  const input: FlowStep[] = many ? [
    ...Array.from({length: 7}, (_, i): FlowStep => ({ id: `source_${i}`, kind: 'read', source: `Source ${i + 1}` })),
    { id: 'combine', kind: 'helper', title: 'Compare the collected findings and verify the evidence before preparing a detailed report', uses: Array.from({length: 7}, (_, i) => `source_${i}`), instructions: 'Only use authorized source observations.' },
    ...Array.from({length: 9}, (_, i): FlowStep => ({ id: `outcome_${i}`, kind: 'act', title: `Prepare outcome ${i + 1} with a long descriptive label that must remain readable`, uses: ['combine'], when: { step: 'combine', field: 'match', equals: i } })),
  ] : steps;
  const diagram = <WorkflowFlow steps={input} actions={['calendar.create','tasks.create']} active={state === 'preview' ? null : 'do_calendar.create'} refused={state === 'blocked' ? 'do_calendar.create' : null} done={state === 'preview' ? [] : ['mail','tasks','desk_read','calendar','choose']} />;
  root.render(<MotionProvider><GlassBackdrop /><main style={{width, maxWidth: 'calc(100% - 32px)', margin: '24px auto', padding: 18, borderRadius: 20, background: 'var(--glass-panel)', position: 'relative'}}>
    <h2 style={{marginBottom: 10}}>How it works</h2>
    {adaptive ? <AdaptiveWorkflow running={state === 'working'} state={{
      revision: 2, decisions: 4, outcome: state === 'blocked' ? 'partial' : 'running',
      steps: [
        {id:'search',title:'Find older travel tickets',tool:'gmail.search',depends_on:[],status:'done'},
        {id:'date',title:'Read the actual travel date',tool:'gmail.get',depends_on:['search'],status:'done'},
        {id:'calendar',title:'Check that day for conflicts',tool:'calendar.search',depends_on:['date'],status:state === 'working' ? 'running' : 'blocked'},
      ],
      events:[{kind:'replan',revision:2,reason:'The exact sender search returned no matches, so search by ticket subject.'},
        ...(correction ? [{kind:'action_corrected',reason:'Use the end time checked as free.',
          before:{end:'2026-12-01T11:30:00+05:30'},after:{end:'2026-12-01T10:30:00+05:30'}}] : [])],
    }} /> : folded ? <details className="setup-how"><summary>Show workflow</summary>{diagram}</details> : diagram}
    <button type="button">Next control</button>
  </main></MotionProvider>);
}
