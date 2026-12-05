import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { AgentBot, botParts, orbHues, paletteStyle } from "./AgentBot";

it("an agent always gets the same bot, and agents rarely look alike", () => {
  expect(renderToStaticMarkup(<AgentBot seed="crew-1" />)).toBe(renderToStaticMarkup(<AgentBot seed="crew-1" />));
  const looks = new Set(Array.from({ length: 60 }, (_, i) => JSON.stringify({ ...botParts(`crew-${i}`), blink: 0 })));
  expect(looks.size).toBeGreaterThan(30);
});

it("an agent is a plain shape, with its actual runtime state", () => {
  const working = renderToStaticMarkup(<AgentBot seed="Inbox Summary" state="working" />);
  expect(working).toContain('data-state="working"');
  expect(working).toContain("living-identity");
  expect(working).toContain("identity-shape");
  expect(working).toContain("identity-orbit"); // turns only while really working
  expect(renderToStaticMarkup(<AgentBot seed="Inbox Summary" state="ready" />)).not.toContain("identity-orbit");
  expect(working).not.toMatch(/Gradient|<filter/);
  expect(renderToStaticMarkup(<AgentBot seed="Inbox Summary" state="ready" />)).toContain('data-state="ready"');
  expect(renderToStaticMarkup(<AgentBot seed="member:c1:planner" />)).toContain("<title>planner</title>");
});

it("a bot is decoration unless it is given a name", () => {
  expect(renderToStaticMarkup(<AgentBot seed="a" />)).toContain('aria-hidden="true"');
  expect(renderToStaticMarkup(<AgentBot seed="a" label="Inbox Summary" />)).toContain('aria-label="Inbox Summary"');
});

it("a library agent wears one of Mavo's six colours", () => {
  expect(String(Object.values(paletteStyle("research"))[0])).toMatch(/^var\(--c-(blue|violet|teal|orange|amber|rose)\)$/);
});
