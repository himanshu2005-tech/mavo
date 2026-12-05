import { useEffect, useRef, useState } from 'react';
import { actionName } from "../lib/plainWords";
import { api } from '../lib/api';
import type { CrewUpdate } from '../lib/crewUpdates';
import { useAppStore } from '../store/app';
import { ActionAccessEditor, type ActionRule } from './ActionAccessEditor';
import '../agent-instructions.css';

export function updateAccessReady(proposal:CrewUpdate|null,grants:string[],rules:Record<string,ActionRule>){
  return !!proposal&&proposal.required.every(c=>c.connected&&!c.blocked&&(c.granted||grants.includes(c.id)))&&proposal.actions.every(a=>rules[a.operation]?.enabled);
}

export function CrewUpdateCard({crewId,id,onSaved}:{crewId:string;id:string;onSaved?:()=>void}) {
  const [proposal,setProposal]=useState<CrewUpdate|null>(null);
  const [scope,setScope]=useState<'run'|'persistent'|null>(null);
  const [grants,setGrants]=useState<string[]>([]);
  const [rules,setRules]=useState<Record<string,ActionRule>>({});
  const [busy,setBusy]=useState(false),[error,setError]=useState<string|null>(null);
  const [reload,setReload]=useState(0);
  const epoch=useAppStore(s=>s.workspaceEpoch), locked=useRef(false);
  useEffect(()=>{
    let live=true;setProposal(null);setError(null);setScope(null);
    api.crewUpdate(crewId,id).then(p=>{if(!live)return;setProposal(p);setGrants(p.required.filter(c=>c.granted).map(c=>c.id));setRules(Object.fromEntries(p.actions.map(a=>[a.operation,a.rule])));}).catch(e=>{if(live)setError(e instanceof Error?e.message:'Could not load this update.');});
    return()=>{live=false;};
  },[crewId,id,epoch,reload]);
  async function save(){
    if(!scope||locked.current)return;
    locked.current=true;setBusy(true);setError(null);
    try{
      const next=await api.applyCrewUpdate(crewId,id,scope,grants,Object.entries(rules).map(([operation,rule])=>({operation,rule})));
      if(epoch!==useAppStore.getState().workspaceEpoch)return;
      setProposal(next);onSaved?.();
    }catch(e){if(epoch===useAppStore.getState().workspaceEpoch)setError(e instanceof Error?e.message:'Could not update this Crew.');}
    finally{locked.current=false;setBusy(false);}
  }
  async function run(){
    setBusy(true);setError(null);
    try{
      const crew=useAppStore.getState().crew.find(c=>c.id===crewId);
      if(!crew?.is_running)await api.startCrew(crewId);
      const result=await api.crewRunNow(crewId);
      if(!result.pending)throw Error(result.answer||'Could not request a run.');
      onSaved?.();
    }catch(e){setError(e instanceof Error?e.message:'Could not run this Crew.');}finally{setBusy(false);}
  }
  const ready=updateAccessReady(proposal,grants,rules);
  return <section className="crew-update-card" aria-label="Review Crew update">
    <h3>{proposal?.status==='applied'?'Crew updated':'Update this Crew'}</h3>
    {!proposal&&!error&&<p role="status">Preparing the review…</p>}
    {proposal&&<>
      <p className="instruction-prompt">{proposal.suggestion.instructions}</p>
      {proposal.status==='applied'?<>
        <p role="status">{proposal.scope==='run'?'New instructions apply to the next run only.':'Saved for every future run.'}</p>
        <p>{proposal.scope==='persistent'&&proposal.suggestion.schedule_time?`Daily at ${proposal.suggestion.schedule_time} · Your computer's local time`:null}</p>
        <button type="button" className="btn-primary" disabled={busy} onClick={()=>void run()}>Run now</button>
      </>:proposal.status==='superseded'?<p>A newer update replaced this proposal. Use the latest review in this chat.</p>:<>
        <div className="instruction-scope" role="group" aria-label="How often should this apply?">
          <button type="button" aria-pressed={scope==='run'} disabled={busy||!proposal.once_keeps_roles} title={!proposal.once_keeps_roles?'Choose Every time to add the proposed specialist roles first.':undefined} onClick={()=>setScope('run')}>Once</button>
          <button type="button" aria-pressed={scope==='persistent'} disabled={busy} onClick={()=>setScope('persistent')}>Every time</button>
        </div>
        {!proposal.once_keeps_roles&&<p className="instruction-hint">This update adds specialist roles. Choose Every time to save those roles first.</p>}
        {scope&&<div className="crew-update-review">
          <p>{scope==='run'?'Next run only. Your recurring instructions and schedule stay unchanged.':proposal.suggestion.schedule_time?`Every day at ${proposal.suggestion.schedule_time} · Local time`:'All future runs'}</p>
          <h4>Specialists</h4>{proposal.composition.agents.map(a=><p key={a.key}><strong>{a.name}</strong> · {a.role}</p>)}
          <h4>Required access</h4>
          <p className="instruction-hint">Approved access is saved for this Crew until revoked, even when instructions apply once. Individual dangerous actions can still require confirmation.</p>
          {proposal.required.map(c=><div key={c.id} className="crew-update-access"><label><input type="checkbox" checked={c.granted||grants.includes(c.id)} disabled={busy||c.granted||!c.connected||!!c.blocked} onChange={e=>setGrants(old=>e.target.checked?[...old,c.id]:old.filter(x=>x!==c.id))}/><span>{c.label}{c.granted?' · Already allowed':''}</span></label>{(!c.connected||c.blocked)&&<><p className="instruction-hint">{c.blocked}</p><button type="button" className="btn-quiet" onClick={()=>useAppStore.getState().setPage('resources')}>{c.blocked?'Review workspace access':'Connect required account access'}</button></>}</div>)}
          {proposal.actions.map(a=><div key={a.operation} className="crew-update-access"><h4>{a.label || actionName(a.operation)}</h4><ActionAccessEditor operation={a.operation} value={rules[a.operation]??a.rule} onChange={rule=>setRules(old=>({...old,[a.operation]:rule}))}/></div>)}
          <button type="button" className="btn-primary" disabled={busy||!ready} onClick={()=>void save()}>{busy?'Updating…':'Update Crew'}</button>
          {!ready&&<p className="instruction-hint">Connect and allow the required access above before updating.</p>}
        </div>}
      </>}
    </>}
    {error&&<p className="ask-error" role="alert">{error} <button className="btn-quiet" onClick={()=>setReload(n=>n+1)}>Reload review</button></p>}
  </section>;
}
