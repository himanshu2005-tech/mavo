import type { CrewInstance } from "../types";
import { agentState } from "./AgentGraph";

/** How many things wait for the person in this agent's room. */
export function waitingCount(crew: CrewInstance): number {
  return (crew.asks?.length ?? 0) + (crew.question ? 1 : 0) + (crew.held ? 1 : 0) + (crew.limit ? 1 : 0);
}

/** The one line under an agent's name: what needs you, what it is doing, or what it last found. */
/** Its status on the left bar, in one word: never its report, a time or "waiting for a
 *  result". What it asks and what it found are in its room, opened when the person clicks. */
export function roomLine(crew: CrewInstance): string {
  if (crew.status === "draft") return "Setting up";
  if (crew.asks?.length || agentState(crew) === "needs") return "Needs you";
  if (agentState(crew) === "working") return "Working";
  return crew.is_running ? "Ready" : "Stopped";
}

/** The agents, in the order they matter: those that need you, then the rest, then
 *  drafts being set up. */
export function roomOrder(crews: CrewInstance[], drafts: CrewInstance[]) {
  const live = crews.filter(c => c.status !== "draft");
  const needs = live.filter(c => waitingCount(c) > 0 || agentState(c) === "needs");
  const rest = live.filter(c => !needs.includes(c));
  return { needs, rest, drafts: [...drafts, ...crews.filter(c => c.status === "draft" && !drafts.some(d => d.id === c.id))] };
}
