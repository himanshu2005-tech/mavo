import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ChatStarters, ChatWelcome } from "../pages/ChatPage";

it("welcomes the user without background agent activity or invented system status", () => {
  const html = renderToStaticMarkup(<ChatWelcome />);
  expect(html).toMatch(/Good (morning|afternoon|evening)./);  // a greeting, no mascot
  expect(html).not.toContain("agent-bot");
  expect(html).toContain("Ask anything, or describe an agent to make.");
  expect(html).not.toContain("agent-life");
  expect(html).not.toContain('data-state="working"');
  expect(html).not.toContain("Connected");
});

it("keeps starter prompts as explicitly non-submitting accessible buttons", () => {
  const html = renderToStaticMarkup(<ChatStarters onPick={() => { throw Error("Must wait for user input"); }} />);
  expect(html).toContain('aria-label="Suggestions"');
  expect(html.match(/type="button"/g)).toHaveLength(3);
  expect(html).toContain("Summarise my important mail every morning");
  expect(html).toContain("Remind me to drink water every hour");
  expect(html).toContain("Plan my day tomorrow from my calendar");
  expect(html).not.toContain("<form");
});
