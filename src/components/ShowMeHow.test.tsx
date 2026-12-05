import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ShowMeHow } from "./ShowMeHow";

it("offers to be shown the way, and only for a real https site", () => {
  const crew = { id: "c1", name: "Placement Watch", status: "active" as const };
  const ready = renderToStaticMarkup(<ShowMeHow crew={crew} url="https://placements.example.com" />);
  expect(ready).toContain("Show me how");
  expect(ready).toContain("Read this list");
  expect(ready).not.toMatch(/<button[^>]*disabled[^>]*>.*Show me how/);
  const blank = renderToStaticMarkup(<ShowMeHow crew={crew} url="" />);
  expect(blank).toMatch(/<button[^>]*disabled[^>]*>.*Show me how/);
});
