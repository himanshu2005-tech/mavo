// Real map and chat components; every account/model/API entry is a read-only fixture.
import { mountWorkspace, attempted, crewFixture } from './workspace-refinement-probe';
import { identityCrew } from './crew-identity-probe';
import { useAppStore } from '../src/store/app';
import { api } from '../src/lib/api';
import { applyTheme } from '../src/lib/theme';
import { startMaterialPreferences, setMaterial } from '../src/lib/materialPreferences';
import { setMotionPreferences } from '../src/lib/motionPreferences';
import type { CrewInstance, PoolResource, Conversation } from '../src/types';

export function mountMap({count=2,chat=true,theme='dark',solid=false}:{count?:number;chat?:boolean;theme?:'dark'|'light';solid?:boolean}={}) {
  applyTheme(theme); startMaterialPreferences(); setMaterial(solid?'solid':'glass');
  mountWorkspace({history:true,map:true}); setMotionPreferences({mode:'subtle'});
  const crews=Array.from({length:count},(_,index):CrewInstance=>{
    const row=index<2?identityCrew(index===0?2:1):crewFixture(`Crew ${index+1}`);
    const name=index===0?'Daily Flow Planner':index===1?'Inbox Pulse':`Research desk ${index+1}`;
    return {...row,id:`map-crew-${index}`,name,route_id:'map-route',
      agents:row.agents?.map(agent=>({...agent,id:`${index}:${agent.key}`,crew_id:`map-crew-${index}`,runtime_state:'waiting'})),
      runtime_state:'waiting',is_running:index%5!==4,
      responsibilities:'Read authorized mail, check the calendar and help prepare the day.',
      created_at:'2026-11-16T08:00:00Z',updated_at:'2026-11-16T08:00:00Z',
      permissions:['model:invoke','google:gmail:read','google:calendar:read','google:tasks:read','weather:read','notifications:show'],
      configuration_plan:{phase:'active',questions:[],missing:[],draft:{name,
        requested_google_resources:['gmail','calendar','tasks'],requested_google_capabilities:['gmail:read','calendar:read','tasks:read'],
        requested_actions:[],requested_notifications:true,requested_device_metrics:false,
      }} as unknown as CrewInstance['configuration_plan'],
    };
  });
  const routes=[{id:'map-route',name:'Mavo Provider',model:'Selected agent model',provider:'airouter' as const,has_credential:true,created_at:'2026-11-16',updated_at:'2026-11-16'}];
  const resources=['gmail','calendar','tasks','weather','drive','contacts'].map((id):PoolResource=>({
    id,name:id,group:'Fixture',kind:id==='weather'?'toggle':'google',description:'Isolated UI fixture',
    connected:true,account:null,level:'read',can_act:false,reads:['read'],readable:['read'],actions:[],
  }));
  const conversation:Conversation={id:'map-chat',title:'Plan my day',planning_crew_id:crews[0]?.id,
    created_at:'2026-11-16T08:00:00Z',updated_at:'2026-11-16T08:00:00Z',messages:[
      {id:'map-user',role:'user',content:'Check my mail and help plan the day, including travel time and preparation.',created_at:'2026-11-16T08:01:00Z'},
      {id:'map-reply',role:'assistant',content:'Your planner can read the connected sources and check your calendar. You can inspect its access and workflow below.',created_at:'2026-11-16T08:02:00Z'},
    ]};
  Object.assign(api,{routes:async()=>routes,pool:async()=>({resources,community:[],playbooks:[]}),
    reminderHistory:async()=>[],
    crew:async()=>crews,coreConversations:async()=>[conversation],
    telegram:async()=>({connected:false,linked:false,alerts:false}),
    recipe:async()=>({steps:[],links:[],problem:null}),
  });
  useAppStore.setState({crew:crews,routes,conversations:[conversation],activeConversationId:conversation.id,chatOpen:chat,chatTab:'chat'});
}
export function unexpectedMapCalls(){return attempted;}
