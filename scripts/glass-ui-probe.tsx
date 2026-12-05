// Isolated UI fixtures, never imported by the app. Read-only mocks; no accounts or inference.
import { createRoot, type Root } from 'react-dom/client';
import { StrictMode } from 'react';
import { MotionProvider } from '../src/components/MotionProvider';
import { MaterialSettings } from '../src/components/MaterialSettings';
import { OnboardingGate } from '../src/components/OnboardingGate';
import { DeleteCrewDialog } from '../src/components/DeleteCrewDialog';
import { DesktopUpdateCard } from '../src/components/DesktopUpdateCard';
import { CrewSetupCard } from '../src/components/CrewSetupCard';
import { api } from '../src/lib/api';
import { applyTheme } from '../src/lib/theme';
import { startMaterialPreferences, setMaterial } from '../src/lib/materialPreferences';
import { setMotionPreferences } from '../src/lib/motionPreferences';
import { useAppStore } from '../src/store/app';
import { mountWorkspace, unmountWorkspace, attempted } from './workspace-refinement-probe';
import { SessionGate } from '../src/components/SessionGate';
import { Home } from '../src/pages/Home';
import { workspaceEntrance } from '../src/lib/sceneEntrance';
import { identityCrew } from './crew-identity-probe';
import type { NavId } from '../src/types';
let root:Root|null=null;
const noop=()=>undefined;
export function mountGlass({theme='dark',history=false,motion='off'}:{theme?:'dark'|'light';history?:boolean;motion?:'subtle'|'off'}={}) {
  root?.unmount();root=null;document.getElementById('glass-probe')?.remove();
  document.documentElement.classList.remove('overlay-root');
  applyTheme(theme);startMaterialPreferences();setMaterial('glass');
  mountWorkspace({history,count:4});setMotionPreferences({mode:motion});
  // Every unanticipated operation is still rejected and recorded by the base fixture.
  Object.assign(api,{
    pool:async()=>({resources:[],community:[],playbooks:[],open_data:[]}),
    resourceAccess:async()=>({weather:false,location:false}),
    connectors:async()=>[],logins:async()=>[],files:async()=>[],actions:async()=>[],reminderHistory:async()=>[],
    googleStatus:async()=>({configured:false,signed_in:false,resources:[],capabilities:[],phase:'idle',error:null,name:null,email:null,client_id:'',has_client_secret:false}),
    firebaseStatus:async()=>({configured:false,signed_in:false,phase:'idle',name:null,email:null,error:null}),
    browserState:async()=>({engine:'fixture',open:false,busy:false,seconds_left:0}),
    telegram:async()=>({connected:false,linked:false,alerts:false,bot_name:null,bot_username:null,chat_name:null,link_url:null}),
    attention:async()=>({enabled:false,digest_minutes:60}),
    planningRoute:async()=>({route_id:null}),autostart:async()=>({supported:false,enabled:false,mode:null}),
    runApprovals:async()=>[],automations:async()=>[],projects:async()=>({folder:null,projects:[]}),
    timeline:async()=>({generated_at:new Date().toISOString(),days:7,upcoming:[],standing:[],recent:[]}),
    crewGraph:async()=>({nodes:[],edges:[]}),
    actionPolicies:async()=>({paused:false,actions:[{operation:'browser.read',group:'Browser',label:'Read a page',authorized:true,rule:{enabled:false,mode:'restricted',domains:['example.test'],folders:[],apps:[],recipients:[]}}]}),
    actionAssignments:async()=>[],
  });
  useAppStore.setState({crew:[identityCrew(1),identityCrew(2),identityCrew(3),{...identityCrew(8),is_running:false,runtime_state:'idle'}],setupDrafts:[]});
}
export function page(name:NavId) {useAppStore.getState().setPage(name);}
function surface(overlay=false) {
  root?.unmount();
  let host=document.getElementById('glass-probe');
  if(!host){host=document.createElement('div');host.id='glass-probe';document.body.append(host);}
  document.documentElement.classList.toggle('overlay-root',overlay);
  host.className='app-shell';
  host.style.cssText='position:fixed;inset:0;z-index:1;overflow:auto;';
  root=createRoot(host);return root;
}
export function showMaterial() {startMaterialPreferences();surface().render(<div style={{maxWidth:640,padding:20}}><MaterialSettings/></div>);}
export function showOnboarding(step:'welcome'|'providers'|'resources'='welcome') {
  Object.assign(api,{onboarding:async()=>({version:1,step,revision:0,account_key:'isolated-fixture',completed_at:null,providers_skipped:false}),status:async()=>({providers:[]})});
  surface().render(<MotionProvider><OnboardingGate><p>Completed</p></OnboardingGate></MotionProvider>);
}
export function showDelete() {surface().render(<DeleteCrewDialog crew={identityCrew(3)} onClose={()=>{root?.unmount();root=null;document.getElementById('glass-probe')?.remove();}}/>);}
export function showSetup() {
  const crew=identityCrew(3,true);
  const plan=crew.configuration_plan!;
  plan.phase='needs_access';plan.questions=[];
  plan.draft.requested_google_resources=['gmail'];plan.draft.requested_google_capabilities=['gmail:read'];
  surface().render(<main style={{maxWidth:620,padding:24,margin:'auto'}}><CrewSetupCard crew={crew}/></main>);
}
export function showToast() {
  const now=new Date().toISOString();
  surface(true).render(<div className="toast-stage" style={{height:'100%',padding:8}}><section className="toast-shell"><DesktopUpdateCard reminder={{id:'visual-only',crew_id:'visual-only',crew_name:'Morning Brief',kind:'crew_update',preview:true,message:'Your day, in focus.\n\n'+Array.from({length:18},(_,i)=>`- **Preview ${i+1}** — A readable report line used to verify scrolling and text contrast.`).join('\n'),scheduled_for:now,local_date:now.slice(0,10)}} busy={false} onDismiss={noop} onOpen={noop} onClose={noop} onSpeak={noop} onToggleFullScreen={noop}/></section></div>);
}
export function unexpectedCalls(){return attempted;}
export function restartEntrance() { workspaceEntrance.reset(); }

// Real startup gates, deliberately delayed. StrictMode exercises setup/cleanup replay.
let sessionReady = false, setupReady = false;
let sessions: (() => void)[] = [], setups: (() => void)[] = [];
export function mountStartupFlow() {
  mountGlass({ motion: 'subtle' }); unmountWorkspace(); workspaceEntrance.reset();
  sessionReady = false; setupReady = false; sessions = []; setups = [];
  api.firebaseStatus = async () => {
    if (!sessionReady) await new Promise<void>(resolve => sessions.push(resolve));
    return { configured: false, signed_in: false, phase: 'idle', error: null } as Awaited<ReturnType<typeof api.firebaseStatus>>;
  };
  api.onboarding = async () => {
    if (!setupReady) await new Promise<void>(resolve => setups.push(resolve));
    return { version: 1, step: 'complete', revision: 1, account_key: 'startup-fixture', completed_at: new Date().toISOString(), providers_skipped: true };
  };
  surface().render(<StrictMode><MotionProvider><SessionGate><OnboardingGate><Home previewTasks={[]} /></OnboardingGate></SessionGate></MotionProvider></StrictMode>);
}
export function releaseStartup() { sessionReady = true; sessions.splice(0).forEach(resolve => resolve()); }
export function releaseOnboarding() { setupReady = true; setups.splice(0).forEach(resolve => resolve()); }
