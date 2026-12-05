import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary";

it("keeps a failed desktop view compact and reloadable", () => {
  const boundary = new ErrorBoundary({ children: null, compact: true });
  boundary.state = { failed: true };
  const html = renderToStaticMarkup(boundary.render());
  expect(html).toContain("orb-stage");
  expect(html).toContain("Reload Mavo desktop icon");
  expect(html).not.toContain("page-content");
});

it("keeps the full main-window error explanation", () => {
  const boundary = new ErrorBoundary({ children: null });
  boundary.state = { failed: true };
  expect(renderToStaticMarkup(boundary.render())).toContain("Your saved data is still on this computer");
});
