import type { CrewAgent, CrewComposition, CrewInstance } from "../types";
import type { BotState } from "../components/AgentBot";

export interface IdentityMember { key: string; name: string; seed: string; state: BotState; planned: boolean }
export function memberIdentitySeed(crewId: string, key: string): string { return `member:${crewId}:${key}`; }
export function compositionOf(crew: CrewInstance): CrewComposition | undefined {
  const plan = crew.configuration_plan as unknown as { composition?: CrewComposition; draft?: { composition?: CrewComposition } } | undefined;
  return plan?.composition ?? plan?.draft?.composition;
}
export function crewIdentityState(crew: CrewInstance, hint?: BotState): BotState {
  if (crew.status === "draft") return hint ?? "idle";
  if (crew.status === "paused") return "stopped";
  if (crew.configuration_plan?.finished) return "done";
  if (!crew.is_running) return "stopped";
  if (crew.cycle?.question || hint === "needs") return "needs";
  const active = crew.agents?.filter(a => a.status === "active") ?? [];
  if (hint === "working" || crew.cycle?.status === "running" || ["working", "running"].includes(crew.runtime_state) || active.some(a => ["working", "running"].includes(a.runtime_state))) return "working";
  if (crew.question || crew.held || ["needs_input", "error", "failed", "blocked"].includes(crew.runtime_state) || active.some(a => ["needs_input", "blocked", "error", "failed"].includes(a.runtime_state))) return "needs";
  return hint ?? "ready";
}
/** A parent stop fences stale child state, just as the runtime does. */
export function memberIdentityState(agent: Pick<CrewAgent, "runtime_state">, crew: CrewInstance, only = false, hint?: BotState): BotState {
  const parent = crewIdentityState(crew, hint);
  if (parent === "stopped" || parent === "done") return parent;
  if (crew.status === "draft" || agent.runtime_state === "draft") return "idle";
  if (["working", "running"].includes(agent.runtime_state)) return "working";
  if (["needs_input", "blocked", "error", "failed"].includes(agent.runtime_state)) return "needs";
  if (agent.runtime_state === "done") return "done";
  return only ? parent : "ready";
}
/** No invented manager: the composition is exactly the active/proposed membership. */
export function identityMembers(crew: CrewInstance, hint?: BotState): IdentityMember[] {
  const agents = crew.agents?.filter(a => a.status === "active") ?? [];
  if (agents.length) return [...agents].sort((a, b) => a.key.localeCompare(b.key)).map(a => ({ key: a.key, name: a.name, seed: memberIdentitySeed(crew.id, a.key), state: memberIdentityState(a, crew, agents.length === 1, hint), planned: false }));
  const proposed = crew.status === "draft" ? compositionOf(crew)?.agents ?? [] : [];
  if (proposed.length) return [...proposed].sort((a, b) => a.key.localeCompare(b.key)).map(a => ({ key: a.key, name: a.name, seed: memberIdentitySeed(crew.id, a.key), state: "idle", planned: true }));
  return [{ key: "legacy", name: crew.name, seed: `crew:${crew.id}`, state: crewIdentityState(crew, hint), planned: false }];
}
export const MAX_IDENTITY_MEMBERS = 8;
const POSITIONS: Record<number, [number, number, number][]> = {
  1: [[32,32,64]], 2: [[21,23,36],[43,41,36]],
  3: [[25,17,32],[46,38,32],[18,46,32]],
  4: [[19,18,31],[44,20,31],[18,43,31],[44,46,31]],
  5: [[32,14,27],[14,28,27],[49,29,27],[21,49,27],[45,50,27]],
  6: [[20,13,25],[45,15,25],[13,34,25],[36,34,25],[21,51,25],[49,51,25]],
  7: [[23,12,23],[44,18,23],[51,40,23],[36,53,23],[14,49,23],[12,28,23],[30,33,23]],
  8: [[14,14,22],[34,11,22],[52,17,22],[20,33,22],[44,34,22],[12,52,22],[32,54,22],[53,52,22]],
};
export function identityPositions(count: number): [number, number, number][] { return POSITIONS[Math.max(1, Math.min(MAX_IDENTITY_MEMBERS, count))]; }
