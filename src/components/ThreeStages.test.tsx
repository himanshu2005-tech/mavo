import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ThreeStages } from "./ThreeStages";

it("says who does each stage: Mavo gathers, its agents think, Mavo does it", () => {
  const html = renderToStaticMarkup(<ThreeStages reads={["Gmail", "Calendar"]} news={false} acts={["Send email", "Create event"]} />);
  for (const text of ["Gather", "Think", "Do", "Reads Gmail and Calendar once", "A checker reviews every change", "Send email and Create event, each checked first"]) expect(html).toContain(text);
  expect(html.match(/<small>Mavo<\/small>/g)).toHaveLength(2);
});

it("for an agent that only reads: no checker, it tells you", () => {
  const html = renderToStaticMarkup(<ThreeStages reads={[]} news acts={[]} />);
  expect(html).toContain("Reads Mavo News once");
  expect(html).not.toContain("checker");
  expect(html).toContain("Tells you on your desktop");
});
