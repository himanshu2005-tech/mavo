import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { EmptyNote } from "./EmptyNote";

it("says an empty place lightly, with an i that explains it (closed until pressed)", () => {
  const html = renderToStaticMarkup(<EmptyNote word="Zip. Nada." line="No agents yet." info="Agents are helpers." />);
  expect(html).toContain("Zip. Nada.");
  expect(renderToStaticMarkup(<EmptyNote word="Zip. Nada." />)).not.toContain("empty-note-line");
  expect(html).toContain('aria-label="What is this?"');
  expect(html).toContain('aria-expanded="false"');
  expect(html).not.toContain("Agents are helpers.");  // the explanation shows when asked for
});
