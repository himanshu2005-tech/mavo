import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Dashboard } from "./Dashboard";

it("opens on tiles: ask, next up, your crew as a graph, today, needs you, latest, connected and ideas", () => {
  const html = renderToStaticMarkup(<Dashboard onGo={() => {}} />);
  expect(html).toContain("What should Mavo do?");
  for (const tile of ["Next up", "Your crew", "Today", "Needs you", "Latest", "Connected", "Try one"]) expect(html).toContain(`aria-label="${tile}"`);
  expect(html).toContain("dash-grid");
  expect(html).toContain("constellation");
});
