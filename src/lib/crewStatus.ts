import type { CrewInstance } from "../types";

const LISTENING: Record<string, string> = {
  whatsapp_message: "Waiting for WhatsApp messages",
  gmail_message: "Waiting for new mail",
  calendar_changed: "Watching your calendar",
  tasks_changed: "Watching your tasks",
};

export function workerLabel(crew: CrewInstance): string {
  if (crew.status === "draft") return "Draft · Not yet added";
  if (crew.configuration_plan?.phase === "needs_access") return "Needs access";
  if (crew.configuration_plan?.phase === "needs_input") return "Needs input";
  if (!crew.is_running) return "Stopped";
  // Say what it is waiting for: "Listening for changes" told no one it was watching WhatsApp.
  if (crew.runtime_state === "waiting_event") return LISTENING[crew.trigger_type] ?? "Listening for changes";
  return ({working:"Working",waiting:"Running",waiting_browser:"Waiting for browser",waiting_event:"Listening for changes",needs_input:"Needs input",budget_paused:"Back tomorrow",error:"Needs attention"} as Record<string,string>)[crew.runtime_state] ?? "Running";
}
