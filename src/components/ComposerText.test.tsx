import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ComposerText } from "./ComposerText";

it("animates only the insertion and retains full text and mention formatting", () => {
  const html = renderToStaticMarkup(<ComposerText text="@Morning Brief" names={["Morning Brief"]} formation={{ id: 1, start: 13, end: 14, value: "@Morning Brief" }} />);
  expect(html).toContain('class="mention-tag"');
  expect(html).toContain('class="letter-formation">f</span>');
  expect(html.replace(/<[^>]+>/g, "")).toBe("@Morning Brief\n");
});

it("ignores stale ranges and escapes text instead of interpreting it as HTML", () => {
  const html = renderToStaticMarkup(<ComposerText text="<script>" names={[]} formation={{ id: 1, start: 0, end: 1, value: "old text" }} />);
  expect(html).not.toContain("letter-formation");
  expect(html).toContain("&lt;script&gt;");
  expect(html).not.toContain("<script>");
});
