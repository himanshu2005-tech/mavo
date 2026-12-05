import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { RepeatLine, TestProgress } from "./TestProgress";

const running = {
  status: "running" as const, message: "", started_at: new Date(Date.now() - 75_000).toISOString(), limit_seconds: 360,
  live: { steps: [{ title: "Headline Reader", status: "done" }, { title: "Brief Writer", status: "running" }, { title: "Outcome check", status: "waiting" }], now: "Writing the brief", second: false, at: "now" },
};

it("shows each step with its state, what it is doing now, and the time", () => {
  const html = renderToStaticMarkup(<TestProgress run={running} />);
  expect(html).toContain("Headline Reader");
  expect(html.match(/data-status="(\w+)"/g)).toEqual(['data-status="done"', 'data-status="running"', 'data-status="waiting"']);
  expect(html).toContain("Writing the brief");
  expect(html).toMatch(/1:1\d so far · it stops by itself at 6:00/);
});

it("says when it is on its second run, and before any step shows, that it is getting ready", () => {
  expect(renderToStaticMarkup(<TestProgress run={{ ...running, live: { ...running.live, second: true } }} />)).toContain("Second run");
  expect(renderToStaticMarkup(<TestProgress run={{ ...running, live: undefined }} />)).toContain("Getting ready");
});

it("says plainly what the second run showed", () => {
  expect(renderToStaticMarkup(<RepeatLine repeat={{ alert: "", quiet: true, repeated: false }} />)).toContain("stayed quiet");
  expect(renderToStaticMarkup(<RepeatLine repeat={{ alert: "x", quiet: false, repeated: true }} />)).toContain("same thing again");
});
