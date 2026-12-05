import { useEffect, useRef, useState } from 'react';
import type { CrewInstance } from '../types';
import type { CrewInstructions } from '../lib/orchestration';
import { api } from '../lib/api';
import { useAppStore } from '../store/app';
import '../agent-instructions.css';

export function instructionText(edit: CrewInstructions['next_run']) {
  return edit?.changes?.responsibilities ?? String(edit?.diff.find(d => d.field === 'responsibilities')?.after ?? '');
}

/** This edits the current Crew only. Saving is explicit, versioned and never grants access. */
export function AgentInstructions({ crew, open, onClose, onSaved, onRun, onAccess, busy = false }: {
  crew:CrewInstance; open:boolean; onClose:()=>void; onSaved:()=>void;
  onRun:()=>Promise<void>; onAccess?:()=>void; busy?:boolean;
}) {
  const [info,setInfo] = useState<CrewInstructions|null>(null);
  const [text,setText] = useState('');
  // Saved instructions always apply to every run from now on (the next-run-only choice is gone).
  const scope = 'persistent' as const;
  const [saving,setSaving] = useState(false);
  const [error,setError] = useState<string|null>(null);
  const [saved,setSaved] = useState(false);
  const [reload,setReload] = useState(0);
  const request = useRef<{key:string;id:string}|null>(null);
  const current = useRef(crew.id); current.current = crew.id;
  const locked = useRef(false);
  const notifySaved = useRef(onSaved); notifySaved.current = onSaved;
  const epoch = useAppStore(s=>s.workspaceEpoch);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setInfo(null); setError(null); setSaved(false); request.current=null;
    api.crewInstructions(crew.id).then(next => {
      if (!live) return;
      setInfo(next); setText(instructionText(next.pending) || next.instructions);
    }).catch(e => { if(live)setError(e instanceof Error?e.message:'Could not load instructions.'); });
    return () => { live=false; };
  },[crew.id,open,reload,epoch]);

  const pendingId = info?.pending?.id;
  useEffect(() => {
    if (!open || !pendingId) return;
    let live = true;
    const timer = window.setInterval(() => {
      if (locked.current) return;
      void api.crewInstructions(crew.id).then(next => {
        if (!live || locked.current || epoch !== useAppStore.getState().workspaceEpoch) return;
        // Refresh the save state without replacing anything the user is currently typing.
        setInfo(next);
        if (!next.pending) notifySaved.current();
      }).catch(e => { if (live) setError(e instanceof Error ? e.message : 'Could not check the saved change.'); });
    }, 4000);
    return () => { live = false; window.clearInterval(timer); };
  }, [open,pendingId,crew.id,epoch]);

  async function save() {
    if (!info || locked.current || !text.trim()) return;
    const target = crew.id;
    const key = JSON.stringify([target,text.trim(),scope,info.version]);
    if (request.current?.key !== key) request.current={key,id:crypto.randomUUID()};
    locked.current=true; setSaving(true); setError(null);
    try {
      const next=await api.saveCrewInstructions(target,{instructions:text.trim(),scope,version:info.version,request_id:request.current.id});
      if(current.current!==target||epoch!==useAppStore.getState().workspaceEpoch)return;
      setInfo(next); setSaved(true); onSaved();
    } catch(e) { if(current.current===target&&epoch===useAppStore.getState().workspaceEpoch)setError(e instanceof Error?e.message:'Could not save instructions.'); }
    finally { locked.current=false; if(current.current===target)setSaving(false); }
  }
  const working=crew.runtime_state==='working';
  const pending=!!info?.pending;
  return <section className="agent-instructions" data-open={open} aria-label={`Instructions for ${crew.name}`}>
    <div className="agent-instructions-reveal" inert={!open} aria-hidden={!open}>
      <div className="agent-instructions-inner">
        <header><div><h3>What {crew.name} should do</h3><p>Only this agent. Your other agents stay unchanged.</p></div><button type="button" className="btn-quiet" onClick={onClose}>Close</button></header>
        {info ? <>
          <label className="instruction-label">Instructions<textarea className="field" rows={6} maxLength={4000} value={text} disabled={saving} onChange={e=>{setText(e.target.value);setSaved(false);}} /></label>
          <p className="instruction-hint">Saved for every run from now on. A run already going finishes as it was. Saving does not grant new resource or action access.</p>
          {(crew.trigger_type==='daily'||crew.template_id==='computer')&&<p className="instruction-hint">This is a fixed routine. Use its settings to change reminder times or device thresholds.</p>}
          {saved&&<div className="instruction-saved" role="status"><strong>{pending?'Saved — applies after the current run':'Saved for every run'}</strong><p>{instructionText(info.pending)||info.instructions}</p></div>}
          {!saved&&info.next_run&&<p className="instruction-hint">Next run override: {instructionText(info.next_run)}</p>}
          <div className="instruction-controls"><button type="button" className="btn-secondary" disabled={saving||!text.trim()} onClick={()=>void save()}>{saving?'Saving…':'Save instructions'}</button>
            {saved&&<button type="button" className="btn-primary" disabled={busy||working||pending||crew.trigger_type==='daily'} onClick={()=>{setSaved(false);void onRun();}}>Run now</button>}
            <button type="button" className="btn-secondary" onClick={()=>useAppStore.getState().refineInChat(crew.id)} title={`Talk to Mavo Core about changing ${crew.name}: what it does, when, what it may use`}>Update crew</button>
            {onAccess&&<button type="button" className="btn-quiet" onClick={onAccess}>Review access</button>}
          </div>
          {saved&&!crew.is_running&&<p className="instruction-hint">Run now starts this agent and resumes its saved schedule.</p>}
          {working&&<p className="instruction-hint">A run is in progress. You can run again once it finishes.</p>}
        </>:!error&&<p role="status">Loading instructions…</p>}
        {error&&<p role="alert" className="ask-error">{error} <button type="button" className="btn-quiet" onClick={()=>setReload(n=>n+1)}>Reload instructions</button></p>}
      </div>
    </div>
  </section>;
}
