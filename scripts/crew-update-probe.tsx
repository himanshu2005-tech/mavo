import { createRoot,type Root } from 'react-dom/client';
import { CrewUpdateCard } from '../src/components/CrewUpdateCard';
import { emptyRule } from '../src/components/ActionAccessEditor';
import { api } from '../src/lib/api';
import type { CrewUpdate } from '../src/lib/crewUpdates';
import { applyTheme } from '../src/lib/theme';
import { attempted,mountWorkspace,unmountWorkspace } from './workspace-refinement-probe';

let root:Root|null=null;
export const calls:unknown[]=[];
export function mountReview(theme:'dark'|'light',connected=true){
  root?.unmount();root=null;mountWorkspace();unmountWorkspace();applyTheme(theme);calls.length=0;
  const proposal:CrewUpdate={id:'review',crew_id:'fixture',status:'proposed',base_version:0,request:'Add my plan to the calendar every day at 9:20 PM',once_keeps_roles:true,
    suggestion:{instructions:'Read my authorized calendar and tasks, plan tomorrow and add verified, conflict-free calendar blocks.',schedule_time:'21:20',every_minutes:null},
    composition:{agents:[{key:'planner',name:'Plan Architect',role:'Research and planning',instructions:'Plan',capabilities:[],depends_on:[],max_model_calls:3,completion_criteria:'A plan'},
      {key:'executor',name:'Outcome Steward',role:'Execution and verification',instructions:'Verify',capabilities:[],depends_on:['planner'],max_model_calls:3,completion_criteria:'Verified results'}],limits:{max_agents:8,concurrency:2,model_calls:12,timeout_seconds:900,delegation_depth:0}},
    required:[{id:'google:calendar:read',label:'Calendar: Read events',connected:true,granted:true},
      {id:'google:calendar:write',label:'Calendar: Create, edit, or delete events',connected,granted:false}],
    actions:[{operation:'calendar.create',label:'Create a calendar event',rule:emptyRule()}]};
  api.crewUpdate=async()=>structuredClone(proposal);
  api.applyCrewUpdate=async(crewId,id,scope,grants,actions)=>{
    calls.push({crewId,id,scope,grants,actions});return {...proposal,status:'applied',scope};
  };
  let host=document.getElementById('crew-update-probe');
  if(!host){host=document.createElement('div');host.id='crew-update-probe';document.body.append(host);}
  host.className='app-shell';host.style.cssText='position:fixed;inset:0;overflow:auto;padding:20px;';
  root=createRoot(host);root.render(<main style={{maxWidth:720,margin:'auto'}}><CrewUpdateCard crewId="fixture" id="review"/></main>);
}
export function unexpectedOperations(){return attempted;}
