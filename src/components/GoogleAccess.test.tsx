import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { GoogleAccess } from "./GoogleAccess";

it("lists each Google service with what Mavo can do there, as short tags", () => {
  const html = renderToStaticMarkup(<GoogleAccess />);
  for (const name of ["Gmail", "Calendar", "Tasks", "Drive", "Contacts", "YouTube"]) expect(html).toContain(`<b>${name}</b>`);
  expect(html).toContain("<span>Send</span>");
  expect(html).toContain("No file contents, no changes.");
  expect(html).not.toContain("—");  // no run-on lines
});

it("shows only what was allowed once Google is connected", () => {
  const html = renderToStaticMarkup(<GoogleAccess granted={["gmail:read", "calendar:read"]} />);
  expect(html).toContain("<b>Gmail</b>");
  expect(html).not.toContain("<span>Send</span>");
  expect(html).not.toContain("<b>Drive</b>");
  expect(renderToStaticMarkup(<GoogleAccess granted={[]} />)).toContain("Nothing allowed yet.");
});
