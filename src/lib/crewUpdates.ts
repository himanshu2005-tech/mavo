import type { CrewComposition } from '../types';
import type { ActionRule } from '../components/ActionAccessEditor';

export interface CrewUpdate {
  id:string;crew_id:string;status:'proposed'|'applied'|'superseded';scope?:'run'|'persistent';base_version:number;
  request:string;once_keeps_roles:boolean;composition:CrewComposition;
  suggestion:{instructions:string;schedule_time:string|null;every_minutes:number|null};
  required:{id:string;label:string;connected:boolean;granted:boolean;blocked?:string|null}[];
  actions:{operation:string;label:string;rule:ActionRule}[];
}
