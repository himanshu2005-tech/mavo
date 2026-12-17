import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { CrewArt } from "./CrewArt";
import { CrewCard, triggerLine } from "./CrewCard";

const crew = (over: Partial<CrewInstance>) => ({ id: "c", name: "Meals", template_id: "schedule", status: "active", is_running: true, runtime_state: "waiting", trigger_type: "daily", review_interval_minutes: 30, schedule_time: null, daily_triggers: [], next_run_at: null, last_runtime_error: null, configuration_plan: undefined, ...over }) as unknown as CrewInstance;

describe("Crew cards", () => {
  it("says in one line when a Crew acts", () => {
    // Mondays only: says Mondays, not "Daily".
    expect(triggerLine(crew({ daily_triggers: [{ time: "09:00", message: "", weekdays: [0], enabled: true }, { time: "19:45", message: "", weekdays: [0], enabled: true }] }))).toMatch(/^Mon\w* at 9:00 am, 7:45 pm$/);
    expect(triggerLine(crew({ daily_triggers: [{ time: "09:00", message: "", weekdays: [0, 1, 2, 3, 4, 5, 6], enabled: true }, { time: "19:45", message: "", weekdays: [0, 1, 2, 3, 4, 5, 6], enabled: true }] }))).toBe("Daily at 9:00 am, 7:45 pm");
    // One day only: its date.
    expect(triggerLine(crew({ daily_triggers: [{ time: "09:00", message: "", weekdays: [6], enabled: true, on_date: "2026-12-20" }] }))).toMatch(/^On 20 Dec at 9:00 am$|^On Dec 20 at 9:00 am$/);
    expect(triggerLine(crew({ trigger_type: "interval", review_interval_minutes: 30 }))).toBe("Every 30 min");
    expect(triggerLine(crew({ trigger_type: "interval", review_interval_minutes: 120 }))).toBe("Every 2 hours");
    expect(triggerLine(crew({ trigger_type: "gmail_message" }))).toBe("When mail arrives");
    expect(triggerLine(crew({ trigger_type: "whatsapp_message" }))).toBe("When a WhatsApp message arrives");
    expect(triggerLine(crew({ trigger_type: "manual" }))).toBe("When you ask");
  });
  it("draws every kind of Crew and falls back for unknown ones", () => {
    const kinds = ["schedule", "communication", "computer", "coding", "health", "fitness", "learning", "research", "project", "files", "operator", "travel", "home", "wellbeing", "personal-admin", "something-new"];
    for (const kind of kinds) expect(renderToStaticMarkup(<CrewArt template={kind} />)).toContain("<svg");
  });
  it("shows the name, status and the right button", () => {
    const html = renderToStaticMarkup(<CrewCard crew={crew({})} busy={false} onOpen={() => {}} onToggle={() => {}} />);
    expect(html).toContain("Meals");
    expect(html).toContain('aria-label="Stop Meals"');
    expect(renderToStaticMarkup(<CrewCard crew={crew({ is_running: false })} busy={false} onOpen={() => {}} onToggle={() => {}} />)).toContain('aria-label="Run Meals"');
  });
});

it("only an agent that stopped or asks something needs the person, not one retrying or resting", async () => {
  const { needsPerson } = await import("./CrewCard");
  expect(needsPerson({ last_runtime_error: "Had a hiccup (the AI model took too long to answer). Trying again in 2 min.", runtime_state: "waiting" } as never)).toBe(false);
  expect(needsPerson({ last_runtime_error: "Used today's AI calls. Back tomorrow.", runtime_state: "budget_paused" } as never)).toBe(false);
  expect(needsPerson({ last_runtime_error: "Inbox Digest is paused: the AI connection is out of credits, three runs in a row.", runtime_state: "error" } as never)).toBe(true);
  expect(needsPerson({ last_runtime_error: null, runtime_state: "waiting" } as never)).toBe(false);
});
