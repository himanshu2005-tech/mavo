import type { CrewInstance } from "../types";
import type { BotState } from "./AgentBot";
import { LivingIdentity } from "./LivingIdentity";
import { crewIdentityState, identityMembers } from "../lib/crewIdentity";

/** One stable Crew sculpture, with real member satellites and runtime-driven motion. */
export function CrewAvatar({ crew, state, label, className }: { crew: CrewInstance; state?: BotState; label?: string; className?: string }) {
  return <LivingIdentity seed={`crew:${crew.id}`} name={crew.name} members={identityMembers(crew, state)} state={crewIdentityState(crew, state)} label={label} className={"agent-bot crew-avatar " + (className ?? "")} />;
}
