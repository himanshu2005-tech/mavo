import { afterEach, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import type { ActionRequest, CrewInstance, CrewRun, Reminder } from "../types";
import { ActivityView, currentProblems, happenings, troubles, type Happening } from "./EmptyPages";
import { useAppStore } from "../store/app";

const crew = (over: Partial<CrewInstance> = {}): CrewInstance => ({
  id: "jobs", name: "Placements Job Watch", status: "active", is_running: true,
  runtime_state: "waiting", last_runtime_error: null, question: null,
  last_run_at: "2026-11-06T12:00:00Z", updated_at: "2026-11-06T12:01:00Z", ...over,
} as CrewInstance);
afterEach(() => useAppStore.setState({crew: []}));
const action = (over: Partial<ActionRequest>): ActionRequest => ({
  id: Math.random().toString(36).slice(2), crew_id: "jobs", crew_name: "Placements Job Watch", source: "crew", operation: "browser.read",
  arguments: {}, status: "completed", result: null, error: null, created_at: "2026-11-06T10:00:00", finished_at: null, ...over,
});

it("says what each agent did in plain words, with what it was about", () => {
  const list = happenings([action({ operation: "browser.open", arguments: { url: "https://www.example.com/jobs" } })], [], []);
  expect(list[0]).toMatchObject({ agent: "Placements Job Watch", what: "Opened a page", target: "example.com", outcome: "done" });
});

it("lists only authoritative current blockers, even without recent failure logs", () => {
  expect(troubles([crew({runtime_state: "error", last_runtime_error: "Reconnect this source.\nDiagnostic detail"})]))
    .toEqual([{agentId: "jobs", agent: "Placements Job Watch", reason: "Reconnect this source.", at: "2026-11-06T12:00:00Z"}]);
  expect(troubles([crew({runtime_state: "needs_input", question: "Which calendar?", last_runtime_error: "An earlier error"})])[0].reason).toBe("Which calendar?");
});

it("keeps old failures in history without showing resolved, paused, deleted or cancelled work as current", () => {
  const list = happenings([
    action({ status: "completed", created_at: "2026-11-06T12:00:00" }),
    action({ status: "failed", error: "Timed out", created_at: "2026-11-06T09:00:00" }),
  ], [], []);
  expect(troubles([crew(), crew({id: "stopped", is_running: false, runtime_state: "error", last_runtime_error: "Google was disconnected"}),
    crew({id: "paused", status: "paused", runtime_state: "error"}), crew({id: "draft", status: "draft", runtime_state: "needs_input"})])).toEqual([]);
  useAppStore.setState({crew: [crew()]});
  const html = renderToStaticMarkup(createElement<{initial?: Happening[]}>(ActivityView, {initial: list}));
  expect(html).not.toContain('aria-label="Needs attention"');
  expect(html).toContain("Failed"); // the audit record was not deleted
  expect(html).not.toContain("tries failed");
});

it("does not let unrelated successful tool operations hide a still-blocked Crew", () => {
  const current = crew({name: "New name", runtime_state: "error", last_runtime_error: "Sending is blocked"});
  const list = happenings([action({status: "completed", operation: "browser.read"})], [], []);
  expect(list[0].outcome).toBe("done");
  expect(troubles([current])[0]).toMatchObject({agent: "New name", reason: "Sending is blocked"});
});

it("projects current problems once per Crew instead of replaying historic attempts", () => {
  const blocked = crew({runtime_state: "needs_input", question: "Sign in to continue"});
  expect(currentProblems([blocked, crew({id: "fine"})])).toEqual([{id: "current:jobs", agentId: "jobs", agent: "Placements Job Watch",
    what: "Sign in to continue", outcome: "failed", reason: "Sign in to continue", at: "2026-11-06T12:00:00Z"}]);
  expect(currentProblems([{...blocked, runtime_state: "working", question: null}])).toEqual([]);
});

it("does not surface stale error text during an automatic retry, a normal wait, or a daily budget pause", () => {
  for (const runtime_state of ["working", "waiting", "waiting_event", "waiting_browser", "budget_paused", "stopped"]) {
    expect(troubles([crew({runtime_state, last_runtime_error: "Old error"})])).toEqual([]);
  }
  expect(troubles([crew({runtime_state: "error", last_run_at: null})])[0]).toMatchObject({reason: "The current run needs attention", at: "2026-11-06T12:01:00Z"});
});

it("sessions and updates join the same timeline, newest first", () => {
  const run = { id: "r", crew_id: "inbox", crew_name: "Inbox Summary", status: "failed", error: "The model took too long.\nmore", result: null, created_at: "2026-11-06T11:00:00" } as unknown as CrewRun;
  const update = { id: "m", crew_id: "inbox", crew_name: "Inbox Summary", message: "3 important mails\nmore", scheduled_for: "2026-11-06T12:00:00" } as unknown as Reminder;
  const list = happenings([], [run], [update]);
  expect(list.map(h => [h.what, h.outcome, h.reason])).toEqual([["3 important mails", "said", undefined], ["Could not finish its work", "failed", "The model took too long."]]);
});
