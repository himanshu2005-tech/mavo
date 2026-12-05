// Real editor, isolated state and fake APIs. Never loaded by the desktop application.
import { useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { AgentInstructions } from '../src/components/AgentInstructions';
import { ConfigurationDiff } from '../src/components/ConversationActivity';
import { api } from '../src/lib/api';
import type { CrewInstructions, ConfigEdit } from '../src/lib/orchestration';
import { applyTheme } from '../src/lib/theme';
import { attempted, crewFixture, mountWorkspace, unmountWorkspace } from './workspace-refinement-probe';

let root: Root|null = null;
let state:CrewInstructions;
let deferred=false;
export const operations:unknown[]=[];
export function mountInstructions(theme:'dark'|'light', wait=false) {
  root?.unmount(); root=null;
  mountWorkspace(); unmountWorkspace(); applyTheme(theme);
  operations.length=0; deferred=wait;
  state={crew_id:'fixture',instructions:'Read important messages. Ask before changing anything.',version:0,next_run:null,pending:null};
  api.crewInstructions=async()=>structuredClone(state);
  api.saveCrewInstructions=async(id,payload)=>{
    operations.push({id,...payload});
    const edit:ConfigEdit={id:payload.request_id,crew_id:id,status:deferred?'deferred':'applied',scope:payload.scope,base_version:state.version,version:state.version+1,
      changes:{responsibilities:payload.instructions},diff:[{field:'responsibilities',label:'Instructions',before:state.instructions,after:payload.instructions}]};
    if(payload.scope==='run')state={...state,next_run:edit};
    else if(deferred)state={...state,pending:edit};
    else state={...state,instructions:payload.instructions,version:state.version+1};
    return {...structuredClone(state),edit};
  };
  let host=document.getElementById('instructions-probe');
  if(!host){host=document.createElement('div');host.id='instructions-probe';document.body.append(host);}
  host.className='app-shell';host.style.cssText='position:fixed;inset:0;overflow:auto;padding:16px';
  root=createRoot(host);root.render(<Fixture/>);
}
function Fixture(){
  const [open,setOpen]=useState(true);
  const crew=crewFixture('fixture');crew.name='Tomorrow Planner';
  return <main style={{maxWidth:850,margin:'auto',minWidth:0}}>
    <button onClick={()=>setOpen(v=>!v)}>Instructions</button>
    <AgentInstructions crew={crew} open={open} onClose={()=>setOpen(false)} onSaved={()=>operations.push('saved')} onRun={async()=>{operations.push('run');}}/>
    <ConfigurationDiff edit={{id:'diff',crew_id:crew.id,scope:'persistent',status:'applied',base_version:0,version:1,
      diff:[{field:'responsibilities',label:'Instructions',before:'Old prompt '.repeat(50),after:'Updated prompt with readable instructions. '.repeat(50)}]}}/>
  </main>;
}
export function finishPending(){state={...state,instructions:state.pending?.changes?.responsibilities??state.instructions,version:state.version+1,pending:null};}
export function unexpectedOperations(){return attempted;}
