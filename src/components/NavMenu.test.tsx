import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { NavMenu } from "./NavMenu";

it("is one menu button until it is opened", () => {
  const html = renderToStaticMarkup(<NavMenu onOpen={() => undefined} />);
  expect(html).toContain('aria-label="Menu"');
  expect(html).toContain('aria-expanded="false"');
  expect(html).not.toContain("Connections");  // the panel is not there until opened
});
