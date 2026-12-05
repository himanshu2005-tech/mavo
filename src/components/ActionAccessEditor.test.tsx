import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ActionAccessEditor, emptyRule } from "./ActionAccessEditor";

const on = (mode: "restricted" | "unrestricted", recipients: string[] = []) => ({ ...emptyRule(), enabled: true, mode, recipients });

it("asks in plain buttons, worded for what is limited, with a line on what the choice means", () => {
  const html = renderToStaticMarkup(<ActionAccessEditor operation="gmail.send" value={on("restricted", ["ravi@example.com"])} onChange={() => undefined} />);
  expect(html).not.toContain("<select");
  for (const label of [">Off<", ">Only people you list<", ">Anyone<"]) expect(html).toContain(label);
  expect(html).toMatch(/aria-pressed="true"[^>]*>Only people you list</);
  expect(html).toContain("It may write only to the people below.");
  expect(html).toContain("ravi@example.com");
});

it("shows no list to fill in when off or without limits, and says what each means", () => {
  const off = renderToStaticMarkup(<ActionAccessEditor operation="gmail.send" value={emptyRule()} onChange={() => undefined} />);
  expect(off).toMatch(/aria-pressed="true"[^>]*>Off</);
  expect(off).toContain("It can&#x27;t do this.");
  expect(off).not.toContain("<textarea");
  const any = renderToStaticMarkup(<ActionAccessEditor operation="gmail.send" value={on("unrestricted")} onChange={() => undefined} />);
  expect(any).toContain("safety checks still apply");
  expect(any).not.toContain("<textarea");
});

it("is Off or Allow for an action with nothing to limit", () => {
  const html = renderToStaticMarkup(<ActionAccessEditor operation="calendar.create" value={on("restricted")} onChange={() => undefined} />);
  expect(html).toMatch(/aria-pressed="true"[^>]*>Allow</);
  expect(html.match(/role="radio"/g)).toHaveLength(2);
});
