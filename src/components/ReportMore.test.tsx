import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Report } from "./Report";

it("offers the rest of a cut list as a button, not a label", () => {
  const text = "Coverage\n\n" + Array.from({ length: 9 }, (_, i) => `- Page ${i + 1} captured`).join("\n");
  const view = renderToStaticMarkup(<Report compact text={text} />);
  expect(view).toMatch(/<button type="button" class="report-more" aria-expanded="false">\+6 more<\/button>/);
  expect(view).not.toContain("Page 9 captured");
  const whole = renderToStaticMarkup(<Report compact truncate={false} text={text} />);
  expect(whole).toContain("Page 9 captured");
  expect(whole).not.toContain("report-more");
});
