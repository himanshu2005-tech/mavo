import type { Conversation, CrewInstance } from "../types";

/** Conversation bindings, not names or the most recently created unrelated Crew. */
export function chatSetupCrews(crews:CrewInstance[], chat:Pick<Conversation,"planning_crew_id"|"planning_crew_ids">|undefined, refining?:string|null) {
  const ids=refining?[refining]:[...(chat?.planning_crew_ids??[]),...(chat?.planning_crew_id?[chat.planning_crew_id]:[])];
  return [...new Set(ids)].flatMap(id=>{const crew=crews.find(c=>c.id===id);return crew?[crew]:[];});
}
