import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import type { CrewInstance, GoogleStatus } from "../types";
import { NeedsAccess, accessNeeds, needsAccess } from "./NeedsAccess";
import { RoomMap, activityState, mapNodes, progressLines } from "./RoomMap";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

const crew = (over: Partial<CrewInstance> = {}) => ({
  id: "c1", name: "Priority Inbox Watch", runtime_state: "needs_setup", permissions: ["model:invoke"],
  configuration_plan: { missing: ["Allow gmail:read", "Allow gmail:body", "Allow desktop updates"] },
  ...over,
}) as unknown as CrewInstance;

const google = (status: Partial<GoogleStatus>) => ({
  status: { signed_in: true, capabilities: ["gmail:read", "gmail:body"], phase: "idle", ...status } as GoogleStatus,
  busy: false, pending: false, error: null, setError: () => undefined, refresh: async () => status as GoogleStatus,
  connect: async () => undefined, cancel: async () => undefined,
});

it("reads what an agent waits on from its setup's own list", () => {
  const needs = accessNeeds(crew({ configuration_plan: { missing: ["Allow gmail:read", "Allow gmail:send", "Allow gmail.send", "Allow calendar:write", "Allow gmail:send", "Allow calendar.create", "Allow desktop updates", "Connect the required Google services", "Review gmail.send recipients limits"] } } as Partial<CrewInstance>));
  // gmail:send and gmail.send are one thing to the person: one switch, said in plain words.
  expect(needs.grants.map(g => [g.label, g.caps, g.ops])).toEqual([
    ["See who emailed you and the subject", ["gmail:read"], []],
    ["Send emails for you", ["gmail:send"], ["gmail.send"]],
    ["Add and change calendar events", ["calendar:write"], ["calendar.create"]],
  ]);
  expect(needs.alerts).toBe(true);
  expect(needs.connect).toBe(true);
  expect(needs.other).toEqual(["Review gmail.send recipients limits"]);  // only limits go to settings
});

it("shows a switch for every thing it asked for, sending included, all on, and one Allow", () => {
  const sender = crew({ configuration_plan: { missing: ["Allow gmail:send", "Allow gmail.send", "Allow desktop updates"] } } as Partial<CrewInstance>);
  const html = renderToStaticMarkup(<NeedsAccess crew={sender} google={google({ capabilities: ["gmail:send"] })} onSettings={() => undefined} />);
  expect(html.match(/role="switch" aria-checked="true"/g)?.length).toBe(2);  // sending, alerts
  expect(html).toContain("Send emails for you");
  expect(html).toContain(">Allow</button>");
  expect(html).not.toContain("gmail.send");
  expect(html).not.toContain("settings");
});

it("asks for an OK with one Allow button when Google is connected", () => {
  const html = renderToStaticMarkup(<NeedsAccess crew={crew()} google={google({})} onSettings={() => undefined} />);
  expect(html).toContain("It needs your OK");
  expect(html).toContain("Read your emails");
  expect(html).toContain(">Allow</button>");
  expect(html).not.toContain("Connect Google");
});

it("offers Connect Google for a service not connected yet, and Reconnect when Google ended the sign-in", () => {
  const connect = renderToStaticMarkup(<NeedsAccess crew={crew()} google={google({ capabilities: [] })} onSettings={() => undefined} />);
  expect(connect).toContain("Connect Google");
  expect(connect).not.toContain(">Allow</button>");
  const expired = google({ expired: true });
  const live = crew({ runtime_state: "waiting", configuration_plan: { missing: [] } } as unknown as Partial<CrewInstance>);
  expect(needsAccess(live, expired.status)).toBe(true);
  expect(needsAccess(live, google({}).status)).toBe(false);
  const html = renderToStaticMarkup(<NeedsAccess crew={live} google={expired} onSettings={() => undefined} />);
  expect(html).toContain("Google access expired");
  expect(html).toContain("Reconnect Google");
});

it("draws the steps it is on, with what it is doing now under the current one", () => {
  const live = crew({ runtime_state: "working", cycle: { run_id: "r", status: "running", started_at: "2026-11-15T13:17:00Z", current: 0, done: 0, total: 2, question: null,
    asked: "Give me inbox summary",
    steps: [{ title: "Read inbox", status: "running" }, { title: "Send summary", status: "waiting" }],
    thoughts: [{ label: "", text: "Reading your Gmail" }, { label: "", text: "Read 14 emails" }, { label: "", text: "Writing it up" }] } } as unknown as Partial<CrewInstance>);
  expect(mapNodes(live).map(n => n.status)).toEqual(["running", "waiting"]);
  expect(progressLines(live.cycle!.thoughts)).toEqual(["Reading your Gmail", "Read 14 emails", "Writing it up"]);
  const html = renderToStaticMarkup(<RoomMap crew={live} />);
  expect(html).toContain("Answering");
  expect(html).toContain("Give me inbox summary");
  expect(html).toContain("Read 14 emails");
  expect(html).toMatch(/data-now="true"[^>]*>.*Writing it up/);
});

it("between runs, shows the path it follows", () => {
  const idle = crew({ cycle: null, configuration_plan: { recipe: { steps: [{ id: "r", kind: "read", source: "gmail" }, { id: "s", kind: "agent", title: "Summarise" }] } } } as unknown as Partial<CrewInstance>);
  expect(mapNodes(idle)).toEqual([{ title: "Your mail", status: "waiting" }, { title: "Summarise", status: "waiting" }]);
  expect(renderToStaticMarkup(<RoomMap crew={idle} />)).toContain(">Workflow<");
});

it("between runs, an agent that plans its own work shows its routine and what it learned", () => {
  const value = crew({ cycle: null, configuration_plan: {
    composition: { agents: [{ key: "reader", name: "Reader" }] },
    routines: { reader: { steps: [{ title: "Read new mail", tool: "observe" }, { title: "Write the brief", tool: "report" }], runs: 3 } },
    lessons: { reader: ["18 Nov: Gmail was down; said so instead of guessing"] },
  } } as unknown as Partial<CrewInstance>);
  expect(mapNodes(value).map(n => n.title)).toEqual(["Read new mail", "Write the brief"]);
  const html = renderToStaticMarkup(<RoomMap crew={value} />);
  expect(html).toContain(">Its routine<");
  expect(html).toContain("Usual");
  expect(html).toContain("What it learned (1)");
  expect(html).toContain("Gmail was down");
});

it("uses existing specialist composition when no recipe has been stored", () => {
  const value = crew({ cycle: null, configuration_plan: { composition: { agents: [{ key: "scan", name: "Opportunity Scout" }, { key: "review", role: "Eligibility review" }] } } } as unknown as Partial<CrewInstance>);
  expect(mapNodes(value).map(n => n.title)).toEqual(["Opportunity Scout", "Eligibility review"]);
  expect(mapNodes(value).every(n => n.status === "waiting")).toBe(true);
});

it("shows scheduled reminders without inventing model steps or fake active work", () => {
  const value = crew({ trigger_type: "daily", is_running: true, runtime_state: "waiting", cycle: null });
  expect(mapNodes(value)).toEqual([{ title: "Deliver your scheduled reminder", status: "waiting" }]);
  expect(activityState(value).word).toBe("Ready");
});

it("does not animate a stale running cycle after its agent was stopped", () => {
  const value = crew({ is_running: false, runtime_state: "waiting", cycle: { status: "running", steps: [{ title: "Read mailbox", status: "running" }], thoughts: [{ text: "Reading private data" }] } } as unknown as Partial<CrewInstance>);
  const html = renderToStaticMarkup(<RoomMap crew={value} />);
  expect(activityState(value).word).toBe("Stopped");
  expect(mapNodes(value)[0].status).toBe("waiting");
  expect(html).not.toContain('data-live="true"');
  expect(html).not.toContain("Reading private data");
});

it.each(["schedule", "communication", "computer", "coding", "health", "fitness", "learning", "research", "project", "files", "operator", "travel", "home", "wellbeing", "personal_admin"])("renders %s agents with an honest empty workflow", template => {
  const value = crew({ template_id: template, cycle: null, configuration_plan: {} as CrewInstance["configuration_plan"], is_running: true, runtime_state: "waiting" });
  const html = renderToStaticMarkup(<RoomMap crew={value} />);
  expect(html).toContain("Activity");
  expect(html).toContain("Its steps show here when it runs.");
  expect(html).not.toContain("In progress");
});

it("labels blocked and failed work without claiming it completed", () => {
  const asking = crew({ runtime_state: "needs_input", cycle: { status: "running", question: "What time should I reserve?", steps: [{ title: "Plan schedule", status: "asking" }] } } as unknown as Partial<CrewInstance>);
  expect(activityState(asking).word).toBe("Needs you");
  expect(renderToStaticMarkup(<RoomMap crew={asking} />)).toContain("Needs you");
  expect(activityState(crew({ runtime_state: "error", cycle: null })).word).toBe("Needs attention");
});

it("does not show starting work while an idle agent needs access", () => {
  const html = renderToStaticMarkup(<RoomMap crew={crew({ cycle: null })} />);
  expect(html).toContain("Needs access");
  expect(html).not.toContain('data-live="true"');
  expect(html).not.toContain("Starting");
});

it("its routine is its own helpers' steps once, not Mavo's Outcome Steward's review", async () => {
  const { routineSteps } = await import("./RoomMap");
  const steward = { key: "outcome", name: "Outcome Steward", role: "Evidence and quality review" };
  const generic = { steps: [{ title: "Look at what it was given" }, { title: "Write it up" }] };
  // Credit Watch: its reader and the steward kept the same two steps; they showed twice.
  expect(routineSteps({ routines: { airouter_credit_reader: generic, outcome: generic }, composition: { agents: [{ key: "airouter_credit_reader", name: "Credit Watch", role: "Reader" }, steward] } }))
    .toEqual(["Look at what it was given", "Write it up"]);
  // A real job's steps, without the steward's write-up tacked on.
  const scout = { steps: [{ title: "Open the posting" }, { title: "Report qualifiers" }] };
  expect(routineSteps({ routines: { outcome: generic, placement_scout: scout }, composition: { agents: [{ key: "placement_scout", name: "Placement Scout", role: "Scout" }, steward] } }))
    .toEqual(["Open the posting", "Report qualifiers"]);
  // Only the steward kept one: that is still shown, rather than nothing.
  expect(routineSteps({ routines: { outcome: generic }, composition: { agents: [steward] } })).toEqual(["Look at what it was given", "Write it up"]);
});
