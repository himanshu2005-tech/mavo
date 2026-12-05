// Isolated artwork and real-component fixture. No backend, model calls, or saved Crew changes.
import { createRoot, type Root } from 'react-dom/client';
import { CrewAvatar } from '../src/components/CrewAvatar';
import { AgentBot, type BotState } from '../src/components/AgentBot';
import { CrewMembers } from '../src/components/CrewMembers';
import { CrewSetupCard } from '../src/components/CrewSetupCard';
import { memberIdentitySeed } from '../src/lib/crewIdentity';
import { startMotionPreferences, setMotionPreferences } from '../src/lib/motionPreferences';
import { crewFixture, mountWorkspace } from './workspace-refinement-probe';
import { useAppStore } from '../src/store/app';
import type { CrewAgent, CrewInstance } from '../src/types';
let root:Root|null=null;
export function identityCrew(count:number,draft=false):CrewInstance {
  const c=crewFixture(`team-${count}`);
  const roles=['Discover','Understand','Prepare','Verify','Research','Compare','Write','Review'];
  const agents=Array.from({length:count},(_,i)=>({id:`member-${count}-${i}`,key:`role-${i}`,crew_id:c.id,name:roles[i],role:roles[i],instructions:'UI fixture only',route_id:null,status:'active',runtime_state:i===0?'working':'waiting',checkpoint:null,definition:{},execution:{}} as CrewAgent));
  const name=count===1?'Inbox Roundup':`${count}-agent Research Desk`;
  return {...c,name,agents:draft?[]:agents,status:draft?'draft':'active',runtime_state:'running',configuration_plan:draft?{phase:'needs_input',questions:['Which sources should I use?'],missing:[],draft:{name,responsibilities:'Review authorized sources and prepare a useful summary.',template_id:'research',trigger_type:'interval',requested_google_capabilities:[],requested_google_resources:[],requested_actions:[],requested_notifications:false,requested_device_metrics:false,daily_call_limit:48,max_model_calls:5,composition:{agents}}} as unknown as CrewInstance['configuration_plan']:null};
}
export function mountIdentities() {
  startMotionPreferences();setMotionPreferences({mode:'subtle'});
  root?.unmount();
  let host=document.getElementById('identity-probe');
  if(!host){host=document.createElement('div');host.id='identity-probe';document.body.append(host);}
  host.style.cssText='position:fixed;inset:0;z-index:99999;overflow:auto;background:var(--background);padding:32px;color:var(--text);';
  root=createRoot(host);
  const states:BotState[]=['idle','ready','working','needs','done','stopped'];
  root.render(<div style={{maxWidth:1120,margin:'auto'}}>
    <h1 style={{fontSize:24,marginBottom:8}}>One identity. Made of its people.</h1><p style={{color:'var(--muted)',marginBottom:24}}>UI test fixtures — no real work or connections.</p>
    <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(220px,1fr))',gap:16}}>{[1,2,3,4,5,6,7,8].map(n=>{
      const c=identityCrew(n);return <section key={n} data-gallery-count={n} style={{padding:18,border:'1px solid var(--border)',borderRadius:12,background:'var(--surface)'}}>
        <div style={{display:'flex',alignItems:'center',gap:16}}><span style={{width:72,height:72,display:'block'}}><CrewAvatar crew={c} label={`${n}-agent Crew`}/></span><div><strong>{n===1?'One agent':`${n} agents`}</strong><div style={{color:'var(--muted)',fontSize:12}}>Crew composition</div></div></div>
        <div style={{display:'flex',gap:10,alignItems:'center',marginTop:16}}>{[28,40].map(size=><span key={size} data-size={size} style={{display:'block',width:size,height:size}}><CrewAvatar crew={c}/></span>)}<span style={{color:'var(--muted)',fontSize:11}}>Actual UI sizes</span></div>
        <div style={{display:'flex',marginTop:16,gap:4}}>{c.agents!.map(a=><span key={a.key} title={a.name} style={{width:28,height:28}}><AgentBot seed={memberIdentitySeed(c.id,a.key)} state={a.runtime_state==='working'?'working':'ready'}/></span>)}</div>
      </section>;
    })}</div>
    <div style={{display:'flex',gap:24,flexWrap:'wrap',margin:'32px 0'}}>{states.map(state=><div key={state} data-gallery-state={state} style={{textAlign:'center'}}><span style={{display:'block',width:64,height:64,marginBottom:8}}><AgentBot seed="member:team-3:role-1" state={state}/></span><small>{state}</small></div>)}<span style={{width:64,height:64}}><AgentBot seed="mavo" state="ready" label="Mavo Core"/></span></div>
    <CrewMembers crew={identityCrew(3)} expanded/>
    <div style={{maxWidth:480}}><CrewSetupCard crew={identityCrew(3,true)}/></div>
  </div>);
}
export function mountIdentityWorkspace() {
  document.getElementById('identity-probe')?.remove();root?.unmount();root=null;
  mountWorkspace({count:0});
  useAppStore.setState({crew:[identityCrew(1),identityCrew(2),identityCrew(3),identityCrew(8)],setupDrafts:[identityCrew(4,true)]});
}
