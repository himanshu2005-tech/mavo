import { describe, expect, it } from "vitest";
import { senderOf } from "../components/AgentInbox";
import { crewKind, kindLabel, runKind } from "./runKind";

const crew = (agents: number, extra: object = {}) => ({ agents: Array.from({ length: agents }, (_, i) => ({ key: "a" + i })), configuration_plan: {}, ...extra }) as never;

describe("Mavo's three ways of working, each by its own name", () => {
  it("names a crew by how it works", () => {
    expect(kindLabel(crewKind(crew(1)), crew(1))).toBe("Solo agent");
    expect(kindLabel(crewKind(crew(4)), crew(4))).toBe("Team · 4 agents");
    expect(kindLabel(crewKind(crew(1, { hidden: true, configuration_plan: { task_run_id: "r1" } })))).toBe("One-time task");
  });
  it("names a run, from Mavo's own word or the run itself", () => {
    expect(runKind({ crew_id: null, steps: [] })).toBe("one_time");
    expect(runKind({ crew_id: "c", steps: [{}, {}] as never })).toBe("team");
    expect(runKind({ crew_id: "c", steps: [{}] as never, kind: "solo" })).toBe("solo");
  });
  it("reads a one-time agent's readable name in the inbox", () => {
    expect(senderOf("One-time ab12cd: Find jobs", false)).toEqual({ label: "Find jobs", task: true });
  });
});
