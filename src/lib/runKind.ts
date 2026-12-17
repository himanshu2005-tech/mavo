import type { CrewInstance, TaskRun } from "../types";

/** Mavo's three ways of working, each by its own name: one agent (it gathers what it needs,
 *  thinks once, then acts), a team of agents handing work on, or a task asked for in chat. */
export type RunKind = "solo" | "team" | "one_time";

export const KIND_NAMES: Record<RunKind, string> = { solo: "Solo agent", team: "Team", one_time: "One-time task" };

/** What each kind means, in one line (the label's tooltip). */
export const KIND_HELP: Record<RunKind, string> = {
  solo: "One agent: it gathers what it needs, thinks once, then acts.",
  team: "Several agents: each does its part and hands the work to the next.",
  one_time: "Asked for in chat: it runs once, and its agents are removed after.",
};

function agentCount(crew: CrewInstance): number {
  const composed = (crew.configuration_plan as { composition?: { agents?: unknown[] } } | undefined)?.composition?.agents?.length ?? 0;
  return Math.max(crew.agents?.length ?? 0, composed);
}

export function crewKind(crew: CrewInstance): RunKind {
  const plan = crew.configuration_plan as { task_run_id?: string } | undefined;
  if ((crew as { hidden?: boolean }).hidden && plan?.task_run_id) return "one_time";
  return agentCount(crew) > 1 ? "team" : "solo";
}

/** A run's kind as Mavo reported it; older replies without it are read from the run itself. */
export function runKind(run: Pick<TaskRun, "crew_id" | "steps"> & { kind?: RunKind }): RunKind {
  if (run.kind) return run.kind;
  if (!run.crew_id) return "one_time";
  return run.steps.length > 1 ? "team" : "solo";
}

export function kindLabel(kind: RunKind, crew?: CrewInstance): string {
  if (kind === "team" && crew) return `${KIND_NAMES.team} · ${agentCount(crew)} agents`;
  return KIND_NAMES[kind];
}
