import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { QuickCreate } from "./QuickCreate";
import { OrbMenu } from "../pages/StatusOverlay";

const noop = () => undefined;
const setup = { id: "x", name: "iPhone Price Watch", status: "draft", ready: true, questions: [], job: "Every 6 hours, check prices.", reads: ["Gmail: read"], does: ["Search the web", "Send you alerts"] };

it("the desktop menu offers New agent, so an agent is made without opening Mavo", () => {
  const html = renderToStaticMarkup(<OrbMenu onNew={noop} headline="3 running" tone="good" running={3} missed={0} pending={0} muted={false} confirmQuit={false} onOpen={noop} onAgents={noop} onMissed={noop} onAttention={noop} onNeed={noop} onMute={noop} onUnmute={noop} onAskQuit={noop} onQuit={noop} />);
  expect(html).toContain("New agent");
});

it("starts with examples to pick, and a box to say what it should do", () => {
  const html = renderToStaticMarkup(<QuickCreate onBack={noop} onOpen={noop} />);
  expect(html).toContain("Remind me to drink water every 2 hours");
  expect(html).toContain('placeholder="What should it do?"');
});

it("a ready draft lists everything it reads and does, with Allow all, Test it first and Open in Mavo", () => {
  const html = renderToStaticMarkup(<QuickCreate onBack={noop} onOpen={noop} initial={{ lines: [{ who: "you", text: "watch prices" }], setup }} />);
  expect(html).toContain("It will read"); expect(html).toContain("Gmail: read");
  expect(html).toContain("It may do"); expect(html).toContain("Send you alerts");
  expect(html).toContain("Allow all and turn on"); expect(html).toContain("Test it first"); expect(html).toContain("Open in Mavo");
});

it("a plain reminder just turns on (no test), and a question offers OK", () => {
  const reminder = renderToStaticMarkup(<QuickCreate onBack={noop} onOpen={noop} initial={{ setup: { ...setup, reads: [], does: ["Send you alerts"], reminder: true } }} />);
  expect(reminder).toContain("Turn it on"); expect(reminder).not.toContain("Test it first");
  const asking = renderToStaticMarkup(<QuickCreate onBack={noop} onOpen={noop} initial={{ setup: { ...setup, ready: false, questions: ["Is ₹70,000 cheap enough?"] } }} />);
  expect(asking).toContain(">OK<"); expect(asking).toContain('placeholder="Your answer…"');
});
