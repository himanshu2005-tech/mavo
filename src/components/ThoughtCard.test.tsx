import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ThoughtCard, isCard } from "./ThoughtCard";

it("draws each action as a card: what, about what, and how it ended", () => {
  const sent = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "gmail.send", outcome: "done", about: "To Ravi: Friday 10:00 works." }} />);
  // An email is drawn as a letter: who it went to, what it said, and that it was sent.
  expect(sent).toContain('class="mail-card"');
  expect(sent).toContain("To Ravi");
  expect(sent).toContain("Friday 10:00 works.");
  expect(sent).toContain("Sent");
  const refused = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "calendar.create", outcome: "refused", about: "Mon 16 Nov, 3:00–3:30 PM", result: "refused: book only a time they offered" }} />);
  expect(refused).toContain('data-outcome="refused"');
  expect(refused).toContain("book only a time they offered");
  expect(refused).not.toContain("refused:");
  const checked = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "find_free_times", outcome: "done", result: "Free: Fri 20 Nov, 10:00–10:45 AM" }} />);
  expect(checked).toContain("Free: Fri 20 Nov");
});

it("leaves plain thinking as text", () => {
  expect(isCard({ label: "", text: "Reading it.", tool: "read" })).toBe(false);
  expect(isCard({ label: "", text: "Thinking" })).toBe(false);
  expect(isCard({ label: "", text: "", tool: "gmail.send" })).toBe(true);
});

it("renders other recorded tools without losing their activity or crashing", () => {
  for (const tool of ["tasks.complete", "gmail.mark_read", "windows.volume", "files.copy", "github.comment"]) {
    const thought = { label: "", text: "", tool, outcome: "done" as const, about: "A verified tool result" };
    expect(isCard(thought)).toBe(true);
    expect(renderToStaticMarkup(<ThoughtCard thought={thought} />)).toContain("A verified tool result");
  }
});

it("draws browser steps too: the page it opened, what it read, a failed step with why", () => {
  const opened = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "browser.open", outcome: "done", about: "airouter.in/dashboard", result: "Dashboard · AIRouter" }} />);
  expect(opened).toContain(">Open<");
  expect(opened).toContain("airouter.in/dashboard");
  expect(opened).toContain("Dashboard · AIRouter");
  expect(opened).not.toContain(">Done<");  // a step that only looks says what it saw
  const failed = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "browser.navigate", outcome: "failed", about: "credits", result: "No link named credits." }} />);
  expect(failed).toContain(">Go to<");
  expect(failed).toContain("No link named credits.");
  expect(failed).toContain('data-outcome="failed"');
});
