import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CrownAlert, crownLine } from "./CrownAlert";
import type { Reminder } from "../types";

const at = new Date().toISOString();
const update = (extra: Partial<Reminder> = {}): Reminder => ({
  id: "r1", crew_id: "c1", crew_name: "Priority Mail Alert", kind: "crew_update", scheduled_for: at, local_date: at.slice(0, 10),
  message: String.raw`\textbf{Priya} needs the signed offer letter by Friday. \href{https://example.com/x}{Open}` + "\nMore below.",
  ...extra,
});
const noop = () => undefined;
const crown = (r: Reminder, foldMs: number | null) => renderToStaticMarkup(
  <CrownAlert reminder={r} foldMs={foldMs} foldKey={0} onOpen={noop} onDismiss={noop} onHold={noop} onRelease={noop} />);

describe("the crown", () => {
  it("says who and the first line in plain words, never LaTeX", () => {
    expect(crownLine(update().message)).toBe("Priya needs the signed offer letter by Friday. Open");
    const html = crown(update(), 8000);
    expect(html).toContain("Priority Mail Alert");
    expect(html).not.toMatch(/\\textbf|\\href/);
    expect(html).toContain("Open</span>");
  });

  it("shows how long a routine alert stays", () => {
    expect(crown(update(), 8000)).toContain('class="crown-timer" style="animation-duration:8000ms"');
  });

  it("one that needs the person asks for review and never runs out", () => {
    const html = crown(update({ kind: "approval", choices: ["Send", "Don't"] }), null);
    expect(html).toContain("Needs you");
    expect(html).toContain("Review</span>");
    expect(html).toContain("data-needs");
    expect(html).not.toContain("crown-timer");
  });
});
