import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { askedFirst, CrewSetupCard, missingNeeds, openLimit } from "./CrewSetupCard";
import { CrewReplyBox } from "./CrewReplyBox";

describe("existing manual Crew without a coordinator plan", () => {
  const crew = {
    id: "manual-crew", permissions: ["model:invoke"], configuration_plan: {},
  } as CrewInstance;

  it("renders without treating the database's empty JSON object as a setup plan", () => {
    expect(renderToString(<CrewSetupCard crew={crew} />)).toBe("");
  });

  it("keeps the Crew message box available", () => {
    expect(renderToString(<CrewReplyBox crew={crew} />)).toContain("Message this Crew");
  });
});

describe("skipping the setup test", () => {
  const draft = { name: "Booker", responsibilities: "Book meetings.", template_id: "schedule", trigger_type: "manual", requested_google_capabilities: [], requested_google_resources: [], requested_actions: [], requested_notifications: false, requested_device_metrics: false, daily_call_limit: 10, max_model_calls: 5 };
  const crew = (plan: Record<string, unknown>, status = "draft") => ({
    id: "c1", name: "Booker", status, template_id: "schedule", trigger_type: "manual", responsibilities: "Book meetings.", permissions: ["model:invoke"], agents: [],
    configuration_plan: { phase: "needs_access", questions: [], missing: ["Complete first-run verification before adding this Crew"], draft, ...plan },
  } as unknown as CrewInstance);

  it("turns it on with no test, and it acts on its own: no asking first", () => {
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: true })} />);
    expect(html).toMatch(/class="btn-primary"[^>]*>Turn it on</);
    expect(html).not.toContain("asks you before");
    expect(html).not.toContain("Try it on a sample first");  // no setup test: it just turns on
    expect(html).not.toContain("Skip test");
  });

  it("says nothing more for an agent that only reads", () => {
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: false })} />);
    expect(html).toContain("Turn it on");
    expect(html).not.toContain("asks you before");
  });

  it("shows role-based run planning instead of a stale fixed path for composed drafts", () => {
    const item = crew({ changes_things: true, workflow_writing: "2026-11-18T10:00:00", composition: {
      agents: [{ key: "planner", name: "Day Architect", role: "Planner", instructions: "Plan the day", capabilities: [], depends_on: [], max_model_calls: 5, completion_criteria: "A usable plan" }],
      limits: { max_agents: 4, concurrency: 2, model_calls: 20, timeout_seconds: 300, delegation_depth: 2 },
    } });
    const html = renderToString(<CrewSetupCard crew={item} />);
    expect(html).toContain("How it works");
    expect(html).toContain("Day Architect");
    expect(html).not.toContain("Writing its full path");
    expect(html).toContain("Turn it on");
    expect(html).toContain("Turn it on");
  });

  it("keeps access and test/add controls visible for a ready but unactivated draft", () => {
    const configured = crew({ phase: "ready", questions: [], missing: [], draft: {
      ...draft, requested_google_resources: ["gmail"], requested_google_capabilities: ["gmail:body"],
    } });
    const html = renderToString(<CrewSetupCard crew={configured} />);
    expect(html).toContain("Gmail: See who emailed you and the subject");
    expect(html).toContain("Gmail: Read your emails");
    expect(html).toContain("Turn it on");
    expect(configured.status).toBe("draft");
  });

  it("while it tests, says only Testing…: no example, nothing to press again", () => {
    const sample = { gmail: [{ sender: "Asha <asha@example.com>", subject: "Quick sync?", text: "Free at 10:00 or 14:00?" }] };
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "running", phase: "writing_sample", message: "Writing a sample email to test it with…", tested_with: "sample", sample } })} />);
    expect(html).toContain("Testing…");
    expect(html).not.toContain("Quick sync?");  // the made-up email itself is never shown
    expect(html).toMatch(/<button[^>]*disabled[^>]*>Turn it on</);  // nothing to press meanwhile
  });

  it("after a test on an example, says how it went, not the example", () => {
    const sample = { gmail: [{ sender: "Asha <asha@example.com>", subject: "Quick sync?", text: "Free at 10:00?" }] };
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "passed", message: "", tested_with: "sample", sample, preview: "Booked 10:00 with Asha." }, missing: [] })} />);
    expect(html).toContain("Test passed.");
    expect(html).not.toContain("Quick sync?");
    expect(html).not.toContain("Booked 10:00");
  });

  it("a workflow's scenarios: how many passed, each one behind Tests", () => {
    const tests = [{ name: "Second offered time free", passed: true, problems: [] }, { name: "Every time busy", passed: false, problems: ["calendar.create: did 1, should do 0"] }];
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "passed", kind: "workflow", message: "All 2 tests passed.", tests }, missing: [] })} />);
    expect(html).toContain("All 2 tests passed.");
    expect(html).toContain('<h4 class="group-title">Tests</h4>');
    expect(html).toContain("✗ Every time busy");
    expect(html).toContain("calendar.create: did 1, should do 0");
  });

  it("lists everything a new agent needs, all off, and will not turn it on until each is allowed", () => {
    const workflow_draft = { final: "desk", steps: [{ id: "read_gmail", kind: "read", source: "gmail" }, { id: "desk", kind: "automation", automation: "agent.desk", uses: ["read_gmail"] }] };
    const asks = { ...draft, requested_google_resources: ["gmail", "calendar"], requested_actions: [{ operation: "gmail.send" }, { operation: "calendar.create" }] };
    const html = renderToString(<CrewSetupCard crew={{ ...crew({ changes_things: true, workflow_draft }), configuration_plan: { phase: "needs_access", questions: [], missing: [], draft: asks, changes_things: true, workflow_draft } } as unknown as CrewInstance} />);
    expect(html).toContain(">Access</p>");
    for (const item of ["Gmail: See who emailed you and the subject", "Calendar: See your calendar"]) expect(html).toContain(item);
    expect(html).not.toMatch(/role="switch" aria-checked="true"/);  // nothing starts allowed
    expect(html).toContain("data-off");
    expect(html).toMatch(/class="btn-primary" disabled=""[^>]*>[^<]*(<[^>]*>)*Turn it on/);
    expect(html).toContain("<summary>More</summary>");
  });

  it("names what is still to allow", () => {
    const needs = missingNeeds([{ operation: "gmail.send" }, { operation: "calendar.create" }], { "gmail.send": { enabled: true } }, ["gmail:read", "calendar:read"], ["gmail:read"]);
    expect(needs).toHaveLength(2);
    expect(needs.join(" ")).toMatch(/Calendar/);
    expect(missingNeeds([{ operation: "gmail.send" }], { "gmail.send": { enabled: true } }, ["gmail:read"], ["gmail:read"])).toEqual([]);
  });

  it("asks each thing once: reading here, sending and booking with the actions", () => {
    const asks = { ...draft, requested_google_resources: ["gmail", "calendar"], requested_google_capabilities: ["gmail:read", "gmail:send", "calendar:read", "calendar:write"], requested_actions: [{ operation: "gmail.send" }, { operation: "calendar.create" }] };
    const html = renderToString(<CrewSetupCard crew={{ ...crew({ changes_things: true }), configuration_plan: { phase: "needs_access", questions: [], missing: [], draft: asks, changes_things: true } } as unknown as CrewInstance} />);
    expect(html).toContain("See who emailed you and the subject");
    expect(html).not.toContain("Send emails");  // the Send email action carries it
    expect(html).not.toContain("Create, edit, and delete events");
    expect(html).toContain("<summary>More</summary>");  // folded even before its plan
  });

  it("a crew run by the guarded agent is turned on directly, with no test of its own", () => {
    const workflow_draft = { final: "desk", steps: [{ id: "read_gmail", kind: "read", source: "gmail" }, { id: "desk", kind: "automation", automation: "agent.desk", uses: ["read_gmail"] }] };
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: true, workflow_draft })} />);
    expect(html).toContain("Turn it on");
    expect(html).toContain("Decides what to do");
    expect(html).not.toContain("Test it first");
  });

  it("a crew that books shows its hours in one line, with Change", () => {
    const workflow_draft = { final: "desk", steps: [{ id: "read_gmail", kind: "read", source: "gmail" }, { id: "read_calendar", kind: "read", source: "calendar" }, { id: "desk", kind: "automation", automation: "agent.desk", uses: ["read_gmail"], params: { start: "09:00", end: "18:00", days: ["mon", "tue", "wed", "thu", "fri"], duration_minutes: 45 } }] };
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: true, workflow_draft })} />);
    expect(html).toContain("Mon–Fri, 9:00 AM–6:00 PM, your time zone · 45 min meetings");
    expect(html).toContain(">Change</button>");
    const noCalendar = { ...workflow_draft, steps: workflow_draft.steps.filter(s => s.source !== "calendar") };
    expect(renderToString(<CrewSetupCard crew={crew({ changes_things: true, workflow_draft: noCalendar })} />)).not.toContain("your time zone");
  });

  it("once its path passed its tests, the card draws the path instead of the agent list", () => {
    const recipe = { final: "send", steps: [{ id: "mail", kind: "read", source: "gmail" }, { id: "send", kind: "act", operation: "gmail.send", args_from: "mail" }] };
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "passed", kind: "workflow", message: "All 8 tests passed." }, recipe, recipe_tested: true, missing: [] })} />);
    expect(html).toContain("Your mail");
    expect(html).toContain("Send the email");
  });

  it("shows the path Core wrote while its tests run, not only once they pass", () => {
    const workflow_draft = { final: "send", steps: [{ id: "mail", kind: "read", source: "gmail" }, { id: "send", kind: "act", operation: "gmail.send", args_from: "mail" }] };
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "running", phase: "testing", kind: "workflow", message: "" }, workflow_draft })} />);
    expect(html).toContain("Testing…");
    expect(html).toContain("Send the email");
    expect(html).not.toContain("3 agents");
  });

  it("says while Core writes the whole path of a draft that changes things", () => {
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: true, workflow_writing: "2026-11-14T12:00:00" })} />);
    expect(html).toContain("Writing its plan…");
  });

  it("a failed test says what email it met, what it should do, what it did and where it stopped", () => {
    const tests = [{ name: "Accepted time is booked", passed: false, problems: ["Bookings: did 0, expected 1"], email: "From Meera: Re: Interview", expected: ["Book Mon 16 Nov 10:00", "Send an email to meera@example.com"], did: ["Nothing"], stopped: ["Understand each email: thread_id is missing"] }];
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "failed", kind: "workflow", message: "0 of 1 tests passed.", tests } })} />);
    for (const text of ["From Meera: Re: Interview", "Should: Book Mon 16 Nov 10:00, Send an email to meera@example.com", "Did: Nothing", "Stopped at Understand each email: thread_id is missing"]) expect(html).toContain(text);
  });

  it("reassures the person while it tries different emails", () => {
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "running", phase: "testing", kind: "workflow", message: "", done: 3, total: 12 } })} />);
    expect(html).toContain("Testing… 3 of 12");
    expect(html).toContain("Testing");
  });

  it("most tests passed: names the cases it may get wrong and lets the person turn it on anyway", () => {
    const tests = [{ name: "Free time", passed: true, problems: [] }, { name: "Busy time", passed: false, problems: ["x"] }, { name: "Cancel", passed: true, problems: [] }];
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "partial", kind: "workflow", message: "Passed 2 of 3 tests. It may not handle some cases well.", tests } })} />);
    expect(html).toContain("Passed 2 of 3 tests. It may not handle some cases well.");
    expect(html).toContain("It may not handle these well:");
    expect(html).toContain("<li>Busy time</li>");
    expect(html).toContain("Turn it on anyway");
  });

  it("under half passed: not recommended, and no turning it on anyway", () => {
    const tests = [{ name: "Free time", passed: false, problems: ["x"] }, { name: "Busy time", passed: false, problems: ["x"] }, { name: "Cancel", passed: true, problems: [] }];
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "failed", kind: "workflow", message: "Passed 1 of 3 tests. Not recommended to turn on yet.", tests } })} />);
    expect(html).toContain("Not recommended to turn on yet.");
    expect(html).not.toContain("Turn it on anyway");
    expect(html).not.toContain("The test didn’t work");
  });

  it("turns an agent on with no setup test to choose or run", () => {
    const workflow_draft = { final: "send", steps: [{ id: "mail", kind: "read", source: "gmail" }, { id: "send", kind: "act", operation: "gmail.send", args_from: "mail" }] };
    const html = renderToString(<CrewSetupCard crew={crew({ changes_things: true, test_level: "quick", workflow_draft })} />);
    expect(html).toContain("Turn it on");
    for (const text of ["Test it first", "Start the test", "4 test emails", "To test it, first"]) expect(html).not.toContain(text);
    const writing = renderToString(<CrewSetupCard crew={crew({ changes_things: true, workflow_writing: "2026-11-14T12:00:00" })} />);
    expect(writing).toContain("Writing its plan…");
    const reads = renderToString(<CrewSetupCard crew={crew({ changes_things: false })} />);
    expect(reads).toContain("Turn it on");
    for (const text of ["Quick check", "Try it on a sample first"]) expect(reads).not.toContain(text);
  });

  it("tells the person it was turned on without a test", () => {
    const html = renderToString(<CrewSetupCard crew={crew({ first_run: { status: "skipped", message: "" }, missing: [] }, "active")} />);
    expect(html).toContain("Turned on without a test.");
    expect(html).not.toContain("asks you before");
    expect(html).not.toContain("Skip test");
  });
});

describe("a crew that reads a website", () => {
  const draft = { name: "Credit Meter", responsibilities: "Check credits on airouter.in every hour.", template_id: "research", trigger_type: "interval", requested_google_capabilities: [], requested_google_resources: [], requested_actions: [{ operation: "browser.open", domains: ["airouter.in"] }, { operation: "browser.read", domains: ["airouter.in"] }], requested_notifications: true, requested_device_metrics: false, daily_call_limit: 10, max_model_calls: 5 };
  const crew = (plan: Record<string, unknown>) => ({
    id: "c2", name: "Credit Meter", status: "draft", template_id: "research", trigger_type: "interval", responsibilities: draft.responsibilities, permissions: ["model:invoke"], agents: [],
    configuration_plan: { phase: "needs_access", questions: [], missing: ["Allow desktop updates"], draft, ...plan },
  } as unknown as CrewInstance);

  it("does not ask to allow desktop updates when its switch is already on", () => {
    expect(renderToString(<CrewSetupCard crew={crew({})} />)).not.toContain("Allow desktop updates");
  });

  it("one way to test it: no Try it first, a quiet link to sign in to its site", () => {
    const html = renderToString(<CrewSetupCard crew={crew({})} />);
    expect(html).not.toContain("Try it first");
    expect(html).toContain("Sign in to airouter.in");
    expect(html).toContain("<summary>More</summary>");
    expect(html).not.toContain("understood-label");
  });
});

describe("the moment a test passes", () => {
  const draft = { name: "Inbox Watch", responsibilities: "Watch my inbox.", template_id: "research", trigger_type: "interval", requested_google_capabilities: [], requested_google_resources: [], requested_actions: [], requested_notifications: true, requested_device_metrics: false, daily_call_limit: 48, max_model_calls: 5 };
  const crew = (status: string) => ({ id: "celebrate-1", name: "Inbox Watch", status: "active", template_id: "research", trigger_type: "interval", responsibilities: "Watch my inbox.", permissions: ["model:invoke"], agents: [],
    configuration_plan: { phase: "needs_access", questions: [], missing: [], draft, first_run: { status, message: "" } } } as unknown as CrewInstance);

  it("celebrates when it sees the test go from running to passed, and not otherwise", () => {
    expect(renderToString(<CrewSetupCard crew={crew("passed")} />)).not.toContain('class="celebrate');  // never seen running
    renderToString(<CrewSetupCard crew={crew("running")} />);
    const html = renderToString(<CrewSetupCard crew={crew("passed")} />);
    expect(html).toContain('class="celebrate"');
    expect(html).toContain("It works");
    expect(html).toContain("Inbox Watch works on its own from now.");
    expect(html).toContain("Test passed.");  // the result line stays, with its details
  });
});

describe("a change it makes is answered with buttons", () => {
  // Temp Cleaner deleted 15.6 GB: its "delete temp files" switch started on, and turning the
  // agent on allowed it without the person choosing.
  const draft = { name: "Temp Cleaner", responsibilities: "Clean temp files.", template_id: "computer", trigger_type: "interval", requested_google_capabilities: [], requested_google_resources: [], requested_actions: [], requested_notifications: false, requested_device_metrics: true, daily_call_limit: 10, max_model_calls: 5,
    device_monitor: { kind: "system", drive: "system", notifications: "alerts", min_free_gb: 5, clean_temp_days: 1, empty_recycle_bin: false } };
  const crew = (status = "draft", permissions = ["model:invoke"], extra: Record<string, unknown> = {}) => ({
    id: "t1", name: "Temp Cleaner", status, template_id: "computer", trigger_type: "interval", responsibilities: "Clean temp files.", permissions, agents: [],
    configuration_plan: { phase: "needs_access", questions: [], missing: [], draft, ...extra },
  } as unknown as CrewInstance);

  it("shows Ask me each time, Allow and Don't allow, none chosen, and waits for an answer", () => {
    const html = renderToString(<CrewSetupCard crew={crew()} />);
    expect(html).toContain("Delete your temp files older than a day");
    for (const words of ["Ask", "Allow", "Off"]) expect(html).toContain(`>${words}</button>`);
    const group = html.match(/<div class="change-choice"[\s\S]*?<\/div>/)![0];
    expect(group).not.toContain('aria-checked="true"');
    expect(html).toContain("data-pending");  // marked as still to answer
    expect(html).toContain('title="Choose Ask, Allow or Off for each change"');
    expect(html).toMatch(/class="btn-primary" disabled=""[^>]*>Turn it on</);
  });

  it("shows a saved agent's answer: asking each time", () => {
    const html = renderToString(<CrewSetupCard crew={crew("active", ["model:invoke", "device:clean_temp"], { cleanup_ask: true, phase: "needs_access" })} />);
    expect(html).toMatch(/aria-checked="true"[^>]*data-choice="ask"/);
  });

  it("shows what it needs only once the critic agreed, or the person chose to go ahead", () => {
    const withCritique = (verdict: "pass" | "fix") => ({ ...crew(), configuration_plan: { phase: "needs_access", questions: [], missing: [], draft: { ...draft, critique: { verdict, covered: ["Cleans temp files"], issues: verdict === "fix" ? ["It never says how much it freed"] : [], revised: false } } } } as unknown as CrewInstance);
    const held = renderToString(<CrewSetupCard crew={withCritique("fix")} />);
    expect(held).not.toContain(">Access</p>");
    expect(held).toContain(">Go ahead anyway</button>");
    expect(held).not.toContain("Turn it on");
    expect(held).not.toContain("Free space: temp files");
    expect(renderToString(<CrewSetupCard crew={withCritique("pass")} />)).toContain(">Access</p>");
  });

  it("shows freeing space once, not again as an action that does the same", () => {
    const both = { ...crew(), configuration_plan: { phase: "needs_access", questions: [], missing: [], draft: { ...draft, requested_actions: [{ operation: "windows.clean_temp", ask: null }] } } } as unknown as CrewInstance;
    const html = renderToString(<CrewSetupCard crew={both} />);
    expect(html.match(/class="change-choice"/g)).toHaveLength(1);
    expect(html).not.toContain("Delete old temp files");
  });

  it("starts a change the person said to ask about on Ask me each time, and nothing else", () => {
    const policies = [{ operation: "windows.clean_temp", read_only: false }, { operation: "gmail.send", read_only: false }, { operation: "gmail.search", read_only: true }];
    expect(askedFirst(policies, [{ operation: "windows.clean_temp", ask: true }, { operation: "gmail.send", ask: null }, { operation: "gmail.search", ask: true }])).toEqual(["windows.clean_temp"]);
  });
});

describe("an action with nowhere listed", () => {
  it("is asked with one 'anywhere' switch on the card, not sent to Action rules", () => {
    expect(openLimit("gmail.send")).toEqual(["recipients", "To anyone"]);
    expect(openLimit("browser.open")).toEqual(["domains", "On any site"]);
    expect(openLimit("tasks.create")).toBeNull();
  });
});
