import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { AgentFlow, type FlowStage } from "./AgentFlow";

const crew = {
  id: "c", name: "Interview Desk", status: "active", trigger_type: "gmail_message", template_id: "communication",
  permissions: ["model:invoke", "google:gmail:read", "google:calendar:read", "google:tasks:read", "notifications:show"],
  configuration_plan: { pipeline: "three_stage", draft: { requested_actions: [{ operation: "gmail.send" }, { operation: "calendar.create" }] } },
} as unknown as CrewInstance;

const tiles = (html: string) => (html.match(/class="af-tile"/g) ?? []).length;

it("between runs: each source and each action is its own tile, and its agents show what they hand each other", () => {
  const html = renderToStaticMarkup(<AgentFlow crew={crew} />);
  expect(tiles(html)).toBe(7);  // Gmail, Calendar, Tasks, What you told Mavo; Send email, Create event, Tell you
  expect(html).toContain("What you told Mavo");
  for (const text of ["Gmail", "New emails, with their full text", "Calendar", "Your events in the next days", "Tasks", "Your open to-dos"]) expect(html).toContain(text);
  expect(html).toContain('class="think-diagram"');  // drawn, not a list of arrows in text
  for (const text of ["Gathered data", "Planner", "Checker", "everything read", "proposed changes", "OK, or what to fix", "final decision", "Decision"]) expect(html).toContain(text);
  expect((html.match(/class="td-edge"/g) ?? []).length).toBe(4);
  expect(html.indexOf("Gather")).toBeLessThan(html.indexOf("Think"));
  expect(html.indexOf("Think")).toBeLessThan(html.indexOf(">Do<"));
});

it("live: each tile with what came in or how it ended, and what each agent actually said", () => {
  const stages: FlowStage[] = [
    { stage: "gather", title: "Get your mail", source: "gmail", status: "done", count: 1 },
    { stage: "gather", title: "Get your calendar", source: "calendar", status: "done", count: 4 },
    { stage: "think", title: "Think it through", status: "done", conversation: [
      { who: "Planner", said: "Proposes: Create event (Hold: interview)" },
      { who: "Checker", said: "That clashes with Team planning." },
      { who: "Planner", said: "Proposes: Create event (Hold: interview, Thu 3 PM)" },
    ] },
    { stage: "do", title: "Do it", status: "running", actions: [
      { op: "gmail.send", text: "Reply to Priya", outcome: "waiting" },
      { op: "calendar.create", text: "Hold: interview", outcome: "running" },
    ] },
  ];
  const html = renderToStaticMarkup(<AgentFlow crew={crew} stages={stages} />);
  for (const text of ["1 email<", "4 events", "That clashes with Team planning.", "Thu 3 PM", "Waiting for your OK", "Doing it", "Reply to Priya"]) expect(html).toContain(text);
  expect(html).toMatch(/data-status="waiting"/);
});

it("an agent that only reads has a planner and no checker, and news is one Mavo News tile", () => {
  const news = { ...crew, permissions: ["feeds:bbc-tech:read", "feeds:the-hindu:read"], configuration_plan: { pipeline: "three_stage" } } as unknown as CrewInstance;
  const html = renderToStaticMarkup(<AgentFlow crew={news} stages={[
    { stage: "gather", title: "Get the news", source: "feeds:bbc-tech", status: "done", count: 5 },
    { stage: "gather", title: "Get the news", source: "feeds:the-hindu", status: "done", count: 7 },
    { stage: "think", title: "Think", status: "running", lines: ["Planner is deciding"] },
  ]} />);
  expect(html).toContain("Mavo News");
  expect(html).toContain("12 headlines");
  expect(html).not.toContain("bbc");
  expect(html).not.toContain("Checker");
  expect((html.match(/class="td-edge"/g) ?? []).length + (html.match(/data-active="true"/g) ?? []).length).toBeGreaterThan(1);
  expect(html).toContain("Planner is deciding");
});

it("looks into Notion are gathered first; only its changes are under Do", () => {
  const poet = { ...crew, permissions: ["model:invoke", "notion:read", "notion:write"], configuration_plan: { pipeline: "three_stage", draft: { requested_actions: [{ operation: "notion.search" }, { operation: "notion.fetch" }, { operation: "notion.update_page" }] } } } as unknown as CrewInstance;
  const html = renderToStaticMarkup(<AgentFlow crew={poet} />);
  const doing = html.slice(html.indexOf(">Do<"));
  expect(html.slice(0, html.indexOf("Think"))).toContain("The page its job names, found and read");
  expect(doing).toContain("Edit a Notion page");
  expect(doing).not.toContain("Search Notion");
  expect(doing).not.toContain("Read a Notion page");
});
