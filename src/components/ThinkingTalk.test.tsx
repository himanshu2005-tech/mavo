import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ThinkingTalk } from "./ThinkingTalk";
import type { FlowStage } from "./AgentFlow";

const think = (conversation: { who: string; said: string }[], lines: string[]): FlowStage[] =>
  [{ stage: "think", title: "Think it through", status: "running", conversation, lines }];

it("shows the planner and checker's talk as a chat, the checker's pass as a tag", () => {
  const html = renderToStaticMarkup(<ThinkingTalk running stages={think([
    { who: "Planner", said: "Proposes: Send & reply (Your summary) using send_mail" },
    { who: "Checker", said: "Fix: the subject should say today's date." },
    { who: "Planner", said: "Proposes: Send & reply (Your summary, 2 Dec)" },
    { who: "Checker", said: "pass" },
  ], ["Checker: the fix is right"])} />);
  expect(html).toContain('data-who="planner"');
  expect(html).toContain('data-who="checker"');
  expect(html).toContain("Fix: the subject should say today&#x27;s date.");
  expect(html).toContain("Looks right");
  expect(html).toContain("using send mail");  // never a technical name
});

it("shows who is thinking right now with a typing bubble, and nothing when there is no talk", () => {
  const html = renderToStaticMarkup(<ThinkingTalk running stages={think([], ["Planner is deciding"])} />);
  expect(html).toContain('aria-label="Planner is thinking"');
  expect(html).toContain("Planner is thinking");
  expect(renderToStaticMarkup(<ThinkingTalk running={false} stages={[]} />)).toBe("");
});
