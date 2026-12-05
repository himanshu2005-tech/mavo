// Visual/interaction fixtures only. Never creates a Crew or calls a provider.
import { useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { ActionAccessEditor } from '../src/components/ActionAccessEditor';
import { ChatRetention } from '../src/components/ChatRetention';
import { ModelInput } from '../src/components/ModelInput';
import { MotionSettings } from '../src/components/MotionSettings';
import { CrewMembers } from '../src/components/CrewMembers';
import { LineSettings } from '../src/components/LinePanel';
import { ChatHistory } from '../src/components/ChatHistory';
import { identityCrew } from './crew-identity-probe';
import { applyTheme } from '../src/lib/theme';
import { startMaterialPreferences, setMaterial } from '../src/lib/materialPreferences';
import { startMotionPreferences, setMotionPreferences } from '../src/lib/motionPreferences';
import { useAppStore } from '../src/store/app';
import { api } from '../src/lib/api';

let root:Root|null=null;
export const calls:string[]=[];
let changes=0,selections=0,submits=0,upstreamChanges=0;
export function menuStats(){return {changes,selections,submits,upstreamChanges,calls};}
function Gallery(){
  const [policy,setPolicy]=useState({enabled:false,mode:'restricted' as const});
  const [model,setModel]=useState('');
  const [route,setRoute]=useState('route-0');
  const [filter,setFilter]=useState('all');
  const [crew,setCrew]=useState(identityCrew(2));
  const [result,setResult]=useState('');
  return <main className="menus-fixture refined-workspace" style={{maxWidth:1100,margin:'auto',padding:24}}>
    <h1 style={{fontSize:24,marginBottom:8}}>Mavo menus</h1><p style={{color:'var(--muted)',marginBottom:24}}>UI fixtures only · No accounts or automations</p>
    <div className="menus-grid" style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(min(100%,300px),1fr))',gap:24}}>
      <section className="list-card" style={{padding:20}}><h2>Action access</h2><ActionAccessEditor operation="browser.open" value={policy} onChange={value=>{changes++;setPolicy(value as typeof policy);}} /></section>
      <section className="list-card" style={{padding:20}}><h2>Model route</h2><label>Agent connection<select className="form-control" aria-label="Agent connection" value={route} onChange={event=>{changes++;setRoute(event.target.value);}}>
        <option value="" disabled>Select a route</option><optgroup label="Saved routes"><option value="route-0">Main Tasks</option><option value="route-1">Local · quick tasks</option><option value="route-2" disabled>Unavailable route</option></optgroup>
        <optgroup label="Large list">{Array.from({length:100},(_,i)=><option value={`long-${i}`} key={i}>Research route {i} — a longer model connection name</option>)}</optgroup>
      </select></label><label style={{display:'block',marginTop:14}}>Disabled<select className="field" aria-label="Disabled connection" disabled><option>Not connected</option></select></label></section>
      <section className="list-card" style={{padding:20}}><h2>Chat history</h2><ChatRetention /></section>
      <section className="list-card" style={{padding:20}}><h2>Model suggestions</h2><form id="model-fixture" onSubmit={event=>{event.preventDefault();submits++;setResult(model);}}>
        <label>Model<ModelInput aria-label="Model ID" name="model" className="form-control" required value={model} onValueChange={setModel} options={Array.from({length:180},(_,i)=>`example/model-${i}`)} /></label><button type="submit" className="btn-primary" style={{marginTop:12}}>Save model</button><output>{result}</output>
      </form></section>
      <section className="list-card" style={{padding:20}}><h2>Filter</h2><label>Show<select aria-label="Filter" className="field" value={filter} onChange={event=>{changes++;setFilter(event.target.value);}}><option value="all">All activity</option><option value="problems">Only problems</option></select></label></section>
      <MotionSettings />
    </div>
    <section style={{marginBlock:24}}><CrewMembers crew={crew} expanded onSelect={()=>{selections++;}} onModel={(key,id)=>{changes++;setCrew(c=>({...c,agents:c.agents!.map(a=>a.key===key?{...a,route_id:id}:a)}));}} /></section>
    <section className="list-card" style={{padding:20,marginBottom:24}}><LineSettings crew={{...crew,id:'line-fixture',configuration_plan:null}} crews={[{...crew,id:'line-source',name:'Source Crew',configuration_plan:null}]} /></section>
    <div className="chat-history-pop" style={{position:'relative',top:0,right:0,width:300,maxHeight:230}}><ChatHistory chats={[{id:'chat',title:'Plan the day and prepare for tomorrow',messages:[],created_at:'2026-11-17',updated_at:'2026-11-17'}]} activeId="chat" pending={{}} disabled={false} onNew={()=>{}} onSelect={()=>{}} onRename={()=>{}} onDelete={()=>{}} /></div>
    <div style={{height:300}}/><section style={{maxWidth:360,marginInlineStart:'auto'}}><label>Low model input<ModelInput aria-label="Low model" className="form-control" value={model} onValueChange={setModel} options={['example/model-0','example/model-1']} /></label></section>
  </main>;
}
export function mountMenus({theme='dark',solid=false,motion=true}:{theme?:'dark'|'light';solid?:boolean;motion?:boolean}={}){
  root?.unmount();calls.length=0;changes=0;selections=0;submits=0;upstreamChanges=0;
  applyTheme(theme);startMaterialPreferences();setMaterial(solid?'solid':'glass');startMotionPreferences();setMotionPreferences({mode:motion?'subtle':'off'});
  for(const key of Object.keys(api))(api as unknown as Record<string,unknown>)[key]=async()=>{calls.push(key);throw Error('Unexpected fixture API: '+key);};
  api.chatRetention=async()=>({hours:24});api.setChatRetention=async hours=>({hours});api.agentMessages=async()=>[];
  api.updateCrew=async(id,payload)=>{upstreamChanges++;return {...identityCrew(1),id,configuration_plan:{upstream:payload.upstream??[]}};};
  useAppStore.setState({routes:[{id:'main',name:'Main Tasks',provider:'ollama',model:'example-model',has_credential:false,created_at:'2026-11-17',updated_at:'2026-11-17'}]});
  let host=document.getElementById('menus-fixture');if(!host){host=document.createElement('div');host.id='menus-fixture';document.body.append(host);}
  host.style.cssText='position:fixed;inset:0;z-index:900;overflow:auto;background:var(--background);color:var(--text);';
  root=createRoot(host);root.render(<Gallery />);
}
