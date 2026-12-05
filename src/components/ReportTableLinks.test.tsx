import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Report } from "./Report";

// A News Pulse alert showed "\href{https://www.npr.org/...}{Read}" as text in every Link cell.
const B = "\\";
const NEWS = [
  `${B}textbf{4 major stories} emerged.`,
  "",
  `${B}section{World ${B}& Business}`,
  `${B}begin{tabular}{llll}`,
  `Topic & Summary & Source, date & Link ${B}${B}`,
  `${B}hline`,
  `US politics & Senate Democrats weigh a leader & NPR, Dec. 1, 2026 & ${B}href{https://www.npr.org/2026/12/01/nx-s1-6058069/democrats-majority-leader}{Read} ${B}${B}`,
  `Economy & Fewer customers and jobs & ${B}textbf{NPR} & ${B}href{https://www.npr.org/2026/12/01/nx-s1-6054157/ice-raids-economy-costs}{Read} ${B}${B}`,
  `${B}end{tabular}`,
].join("\n");

it("turns links and bold inside a table's cells into a link and bold, never raw LaTeX", () => {
  const html = renderToStaticMarkup(<Report compact text={NEWS} truncate={false} />);
  expect(html).not.toContain(`${B}href`);
  expect(html).not.toContain(`${B}textbf`);
  expect(html).toContain('href="https://www.npr.org/2026/12/01/nx-s1-6058069/democrats-majority-leader"');
  expect(html).toMatch(/<a class="report-link"[^>]*>Read<\/a>/);
  expect(html).toContain("<strong>NPR</strong>");
});

it("labels every cell with its column, so a narrow alert can stack the rows", () => {
  const html = renderToStaticMarkup(<Report compact text={NEWS} truncate={false} />);
  expect(html).toContain('data-label="Topic"');
  expect(html).toContain('data-label="Link"');
});
