import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { ActionRequest, RunApproval } from "../types";
import { WaitingRow, waitingOf } from "./WaitingChanges";

const command = { id: "a1", kind: "command", crew_id: "c1", crew_name: "Disk", created_at: "", sha256: "f".repeat(64), changed: false, trusted: false, project: "", command: "Get-ChildItem C:\ -Directory", folder: "C:\\", reason: "Sizing system folders can take a long time." } as RunApproval;
const change = { id: "a2", crew_id: "c1", crew_name: "Disk", source: "crew", operation: "calendar.create", arguments: {}, status: "pending", target_summary: "Fri 20 Nov, 10:00 AM", result: null, error: null, created_at: "", finished_at: null } as ActionRequest;

it("lists what a crew waits on: a held command with its reason, and other changes", () => {
  const items = waitingOf([command], [change, { ...change, id: "a3", status: "completed" }, { ...change, id: "a1", operation: "terminal.run" }], crew => crew === "c1");
  expect(items.map(i => i.id)).toEqual(["a1", "a2"]);
  expect(items[0]).toMatchObject({ title: "Run a command", detail: "Get-ChildItem C:\ -Directory", reason: "Sizing system folders can take a long time." });
  expect(items[1].detail).toBe("Fri 20 Nov, 10:00 AM");
  expect(waitingOf([command], [change], crew => crew === "other")).toEqual([]);
});

it("asks like a permission prompt: numbered choices, and a way to say what to do instead", () => {
  const [held, other] = waitingOf([command], [change], () => true);
  const run = renderToStaticMarkup(<WaitingRow item={held} onDone={() => undefined} />);
  expect(run).toContain("<kbd>1</kbd><span>Yes, run it</span>");
  expect(run).toContain("<kbd>2</kbd><span>No, and tell it what to do instead</span>");
  expect(run).toContain("Get-ChildItem C:\ -Directory");
  expect(renderToStaticMarkup(<WaitingRow item={other} onDone={() => undefined} />)).toContain("<kbd>1</kbd><span>Yes, do it</span>");
  const changed = renderToStaticMarkup(<WaitingRow item={{ ...held, run: { ...command, changed: true } }} onDone={() => undefined} />);
  expect(changed).toMatch(/<button[^>]*disabled[^>]*><kbd>1<\/kbd><span>Yes, run it/);  // a command that changed is never run unseen
});

it("offers to trust the project only for a script, where Mavo can", async () => {
  const { optionsFor } = await import("./WaitingChanges");
  const [held] = waitingOf([command], [], () => true);
  expect(optionsFor(held).map(o => o.label)).toEqual(["Yes, run it", "No, and tell it what to do instead"]);
  const script = { ...held, run: { ...command, kind: "script" } } as unknown as typeof held;
  expect(optionsFor(script).map(o => o.key)).toEqual(["1", "2", "3"]);
  expect(optionsFor(script)[1]).toMatchObject({ trust: true, yes: true });
});

it("shows the answers the agent itself expects, then always a way to say something else", async () => {
  const { optionsFor } = await import("./WaitingChanges");
  const choices = [{ say: "Yes, book Thu 10:00", go: true }, { say: "Make it Friday instead", go: false }];
  const [item] = waitingOf([], [{ ...change, choices }], () => true);
  expect(optionsFor(item)).toEqual([
    { key: "1", label: "Yes, book Thu 10:00", yes: true },
    { key: "2", label: "Make it Friday instead", yes: false, say: "Make it Friday instead" },
    { key: "3", label: "Something else…", yes: false },
  ]);
  // Only alternatives given: a plain yes is still there, so it can always go ahead.
  const [only] = waitingOf([], [{ ...change, choices: [{ say: "Skip this one", go: false }] }], () => true);
  expect(optionsFor(only).map(o => o.label)).toEqual(["Yes, do it", "Skip this one", "Something else…"]);
});
