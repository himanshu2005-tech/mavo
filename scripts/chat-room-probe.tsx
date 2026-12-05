// Isolated room interaction fixture. No real accounts, agents, or model calls.
import { mountWorkspace, crewFixture, attempted } from './workspace-refinement-probe';
import { api } from '../src/lib/api';
import { useAppStore } from '../src/store/app';
import { applyTheme } from '../src/lib/theme';
import type { CrewInstance, TaskRun } from '../src/types';

let stops = 0;
let retention: 0 | 24 = 24;
export function roomStats() { return {stops,retention,attempted}; }

export function mountRoom({widthTheme='dark', daily=false}:{widthTheme?:'dark'|'light';daily?:boolean}={}) {
  mountWorkspace(); applyTheme(widthTheme); stops=0; retention=24;
  const now = new Date().toISOString();
  const old = new Date(Date.now()-3600000).toISOString();
  let crew = {...crewFixture('room-fixture'),name:'Daily Flow Planner', trigger_type:daily?'daily':'interval',
    runtime_state:'working',cycle:daily?null:{run_id:'active-run',status:'running',started_at:old,
      current:1,done:1,total:2,steps:[{title:'Reading your email',status:'done'},{title:'Agent decides, through checked tools',status:'running'}],
      thoughts:[{label:'item',text:'This run · gmail.search',tool:'gmail.search',outcome:'done'}, {label:'item',text:'Reading it.'}],question:null},
  } as unknown as CrewInstance;
  const prior: TaskRun = {id:'scheduled-report',title:'Daily plan',crew_id:crew.id,status:'done',created_at:old,finished_at:old,
    result:'Your train is on November 25. Pack the evening before; leave for the station early.',error:null,used_calls:1,budget_calls:5,steps:[],conversation_id:null};
  api.chatRetention = async () => ({hours:retention});
  api.setChatRetention = async hours => {retention=hours; return {hours};};
  api.crew = async () => [crew];
  api.crewAsks = async () => [];
  api.crewTasks = async () => [prior];
  api.crewRuns = async () => [];
  api.crewInstructions = async () => ({crew_id:crew.id,instructions:crew.responsibilities,version:0,next_run:null,pending:null});
  api.reminderHistory = async () => [{id:'daily-reminder',crew_id:crew.id,crew_name:crew.name,message:'Time for breakfast.',scheduled_for:old,local_date:old.slice(0,10),status:'delivered'}];
  api.stopTask = async () => {stops++; crew={...crew,cycle:null,runtime_state:'waiting'}; useAppStore.getState().upsertCrew(crew); return {...prior,id:'active-run',status:'stopped',finished_at:now};};
  api.stopCrew = async () => {crew={...crew,cycle:null,is_running:false,runtime_state:'stopped'};return crew;};
  useAppStore.setState({crew:[crew]});
  useAppStore.getState().openAgent(crew.id);
}
