import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ActionDefaults, GROUPS, groupState } from "./ActionDefaults";
import { emptyRule } from "./ActionAccessEditor";

const p = (operation: string, enabled = false, available = true) => ({ operation, available, rule: { ...emptyRule(), enabled } });

it("a group is on only when every action in it is allowed", () => {
  const send = GROUPS.find(g => g.key === "send")!;
  expect(groupState(send, [p("gmail.send", true), p("gmail.draft", true)]).on).toBe(true);
  expect(groupState(send, [p("gmail.send", true), p("gmail.draft")]).on).toBe(false);
  expect(groupState(send, [p("gmail.send", true, false)]).ops).toHaveLength(0);
});

it("setup offers one switch per kind of action, Google ones only once Google is connected", () => {
  const policies = [p("gmail.send"), p("gmail.draft"), p("calendar.create", true), p("browser.open", true), p("browser.read", true), p("browser.click")];
  const without = renderToStaticMarkup(<ActionDefaults initial={{ policies, connected: [] }} />);
  expect(without).toContain("What Mavo may do");
  expect(without).toContain("Open and read websites");
  expect(without).not.toContain("Send email");
  const withGoogle = renderToStaticMarkup(<ActionDefaults initial={{ policies, connected: ["google"] }} />);
  expect(withGoogle).toContain("Send email");
  expect(withGoogle).toMatch(/aria-checked="true" aria-label="Add and change calendar events"/);
  expect(withGoogle).toMatch(/aria-checked="false" aria-label="Send email"/);
  expect(withGoogle).toContain("Each new agent still asks for its own");
});

it("setup's files say whether Mavo could read each one", async () => {
  const { SetupFiles, readLine } = await import("./SetupFiles");
  const pdf = { id: "1", name: "resume.pdf", kind: "application/pdf", size: 1000, words: 412, added_at: "" };
  const scan = { ...pdf, id: "2", name: "scan.pdf", words: 0 };
  expect(readLine(pdf)).toBe("Read: 412 words");
  expect(readLine(scan)).toMatch(/Couldn't read any text/);
  expect(readLine({ ...pdf, kind: "image/png", words: 0 })).toMatch(/picture/);
  const html = renderToStaticMarkup(<SetupFiles initial={[pdf, scan]} />);
  expect(html).toContain("Your files");
  expect(html).toContain("resume.pdf");
  expect(html).toMatch(/data-unread="true"/);
});
