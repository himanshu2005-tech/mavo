import { expect, it } from "vitest";
import { levelName, setupCardKey } from "./firstRun";

const crew = (first_run: Record<string, unknown>) => ({ id: "c", configuration_plan: { draft: { name: "x" }, first_run } });

it("keeps the setup card in place while its test moves on, and rebuilds it when the outcome changes", () => {
  const a = setupCardKey(crew({ status: "running", live: { steps: [{ title: "Reader", status: "running" }], now: "Reading" } }));
  const b = setupCardKey(crew({ status: "running", live: { steps: [{ title: "Reader", status: "done" }], now: "Writing" }, done: 3 }));
  expect(a).toBe(b);
  expect(setupCardKey(crew({ status: "passed", preview: "Brief" }))).not.toBe(a);
});

it("names the test mode as the person chose it", () => {
  expect(levelName({ level: "thorough" })).toBe("Thorough");
  expect(levelName({ level: "quick" })).toBe("Quick check");
  expect(levelName({ level: "standard", kind: "workflow" })).toBe("Standard");
  expect(levelName({})).toBeNull();
});
