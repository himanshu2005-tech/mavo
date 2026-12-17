import type { CrewInstance } from "../types";
import type { BotState } from "./AgentBot";
import { crewIdentityState } from "../lib/crewIdentity";
import { initialsOf } from "./Monogram";

/** An agent's face: its initials in its own colour, the way a team tool shows a person. Its state
 *  rides along as data-state for the frame around it; the face itself never moves. */
export function CrewAvatar({ crew, state, label, className }: { crew: CrewInstance; state?: BotState; label?: string; className?: string }) {
  return <svg className={"agent-bot crew-avatar crew-initials " + (className ?? "")} viewBox="0 0 32 32" data-state={crewIdentityState(crew, state)}
    role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <title>{crew.name}</title>
    <text x="16" y="20.6" textAnchor="middle">{initialsOf(crew.name)}</text>
  </svg>;
}
