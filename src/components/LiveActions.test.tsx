import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { CrewCycle, Thought } from "../types";
import { LiveActions, liveRows } from "./LiveActions";

const thoughts: Thought[] = [
  { label: "", text: "Opening the credits page", tool: "action", aid: "a1", op: "browser.open", outcome: "running" },
  { label: "", text: "Opening the credits page", tool: "action", aid: "a1", op: "browser.open", outcome: "done" },
  { label: "", text: "", tool: "browser.open", outcome: "done", about: "airouter.in/credits", result: "Credits", aid: "a1" },
  { label: "", text: "Reading your credits", tool: "action", aid: "a2", op: "browser.read", outcome: "running" },
];

it("each action is one row in its own words, its state the latest, its page its detail", () => {
  const rows = liveRows(thoughts);
  expect(rows.map(r => [r.text, r.state])).toEqual([["Opening the credits page", "done"], ["Reading your credits", "running"]]);
  expect(rows[0].detail?.about).toBe("airouter.in/credits");
  expect(liveRows([{ label: "", text: "Read 14 emails" }, { label: "", text: "Writing it up" }]).map(r => r.state)).toEqual(["done", "running"]);
});

it("draws a run live: its steps, a bar, and the actions ticked off", () => {
  const cycle = { run_id: "r", status: "running", started_at: new Date().toISOString(), steps: [{ title: "Opening airouter.in", status: "done" }, { title: "Reading your credits", status: "running" }], current: 1, done: 1, total: 2, question: null, thoughts } as CrewCycle;
  const html = renderToStaticMarkup(<LiveActions cycle={cycle} />);
  expect(html).toContain("Opening the credits page");
  expect(html).toContain('aria-label="Done"');
  expect(html).toContain('aria-label="Working"');
  expect(html).toContain("la-bar");
  // One segment per step: the first done, the second being worked on now.
  expect(html).toContain('<div class="la-bar la-segments" aria-hidden="true"><i data-state="done"></i><i data-state="now"></i></div>');
  expect(html).toContain("Step 2 of 2");
  expect(html).toContain('<span class="la-pulse" data-state="running" role="img" aria-label="Working">');
});

it("uses readable tool names and does not mark refused actions as done", () => {
  const [row] = liveRows([{label:"item", text:"This run · calendar.create",tool:"calendar.create",outcome:"refused"}]);
  expect(row.text).toBe("Book");
  expect(row.state).toBe("failed");
});

it("offers a stop control and keeps technical work collapsed", () => {
  const cycle = {run_id:"r",status:"running",started_at:new Date().toISOString(),steps:[],done:0,total:1,thoughts:[]} as unknown as CrewCycle;
  const html = renderToStaticMarkup(<LiveActions cycle={cycle} onStop={async () => {}} />);
  expect(html).toContain('aria-label="Stop this run"');
  expect(html).toContain('<details class="la-work-details">');
  expect(html).not.toContain('<details open');
});

it("does not animate ongoing work while waiting for a human answer", () => {
  const cycle = {run_id:"r",status:"needs_you",started_at:new Date().toISOString(),steps:[],done:0,total:1,thoughts:[]} as unknown as CrewCycle;
  const html = renderToStaticMarkup(<LiveActions cycle={cycle} onStop={async () => {}} />);
  expect(html).toContain("Waiting for your answer");
  expect(html).toContain('aria-label="Stop this run"');
  expect(html).not.toContain('aria-label="Working"');
});
