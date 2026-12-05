// Isolated current-state activity fixtures. No live backend, accounts or model calls.
import { createRoot, type Root } from 'react-dom/client';
import { ActivityView, happenings } from '../src/pages/EmptyPages';
import { api } from '../src/lib/api';
import { useAppStore } from '../src/store/app';
import { applyTheme } from '../src/lib/theme';
import { identityCrew } from './crew-identity-probe';
import type { ActionRequest } from '../src/types';

let root: Root | undefined;
let refreshFails = false;
let finish: (() => void) | undefined;
let nextCrew = [] as ReturnType<typeof identityCrew>[];
const blocked = () => ({...identityCrew(1), id: 'current', name: 'Current inbox worker', status: 'active' as const,
  is_running: true, runtime_state: 'error', last_runtime_error: 'Calendar authorization is required.', question: null});
const actions: ActionRequest[] = [
  {id:'old',crew_id:'removed',crew_name:'_agent_removed',source:'crew',operation:'gmail.send',arguments:{},status:'rejected',error:'Google was disconnected; this action was cancelled.',result:null,created_at:'2026-11-14T12:00:00Z',finished_at:'2026-11-14T12:00:01Z'},
  {id:'recent',crew_id:'current',crew_name:'Current inbox worker',source:'crew',operation:'calendar.create',arguments:{},status:'failed',error:'Previous failure in the audit log',result:null,created_at:new Date().toISOString(),finished_at:new Date().toISOString()},
];
export function mount(realLoad = false) {
  root?.unmount(); document.querySelector('#activity-current-probe')?.remove();
  applyTheme('dark'); refreshFails = false;
  nextCrew = [blocked()]; useAppStore.setState({crew: nextCrew, deletedCrewIds: []});
  Object.assign(api, {
    actions: async () => {if (refreshFails) throw Error('Fixture offline'); return actions;},
    crewRuns: async () => [], reminderHistory: async () => [], crew: async () => nextCrew,
  });
  const host = document.createElement('div'); host.id='activity-current-probe'; host.className='app-shell';
  host.style.cssText='position:fixed;inset:0;overflow:auto;background:var(--background);z-index:9999;padding:24px;';
  document.body.append(host); root=createRoot(host);
  root.render(<main style={{maxWidth:700,margin:'auto'}}><ActivityView initial={realLoad ? undefined : happenings(actions,[],[])} /></main>);
}
export function resolve() { nextCrew = [{...blocked(),runtime_state:'waiting',last_runtime_error:null}]; useAppStore.setState({crew: nextCrew}); }
export function remove() { nextCrew=[]; useAppStore.getState().removeCrew('current'); }
export function failRefresh() { refreshFails = true; }
export function delayRefresh() {
  const snapshot = nextCrew;
  api.crew = () => new Promise(resolve => {finish = () => resolve(snapshot);});
}
export function finishRefresh() {finish?.();}
export function switchAccount() {
  nextCrew=[];
  Object.assign(api, {actions: async()=>[], crewRuns: async()=>[], reminderHistory: async()=>[], crew: async()=>[]});
  useAppStore.setState(s=>({crew:[],workspaceEpoch:s.workspaceEpoch+1}));
}
