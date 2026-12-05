import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Report, cellsOf } from "./Report";

// The News Pulse digest showed BBC headlines as raw "\href{...RSS" text: the & in the link's
// address was taken for a new column.
const B = "\\";
const NEWS = [
  `${B}textbf{230 items} read; the 2 leading stories are below.`,
  "",
  `${B}section{Politics and world}`,
  `${B}begin{tabular}{llll}`,
  `Source & Date & Headline & Summary ${B}${B}`,
  `BBC News & 2 Dec 2026, 10:51 GMT & ${B}href{https://www.bbc.co.uk/news/articles/a?at_medium=RSS&at_campaign=rss}{Republicans say Huang was evasive} & Republicans accused him of evading questions. ${B}${B}`,
  `NPR & 2 Dec 2026, 15:52 IST & China and North Korea draw closer & Xi and Kim agreed to deepen cooperation. ${B}${B}`,
  `${B}end{tabular}`,
].join("\n");

it("keeps an & inside a link's address in its cell", () => {
  expect(cellsOf(`a & ${B}href{https://x.io/?p=1&q=2}{Read} & c ${B}& d`)).toEqual(["a ", ` ${B}href{https://x.io/?p=1&q=2}{Read} `, ` c ${B}& d`]);
});

it("shows a news table as stories: linked headline, summary, then source and time", () => {
  const html = renderToStaticMarkup(<Report text={NEWS} truncate={false} />);
  expect(html).not.toContain("href{");
  expect(html).not.toContain("<table");
  expect(html).toContain('class="report-stories"');
  expect(html).toMatch(/<h5><a[^>]*href="https:\/\/www.bbc.co.uk\/news\/articles\/a\?at_medium=RSS&amp;at_campaign=rss"[^>]*>Republicans say Huang was evasive<\/a>/);
  expect(html).toContain("Republicans accused him of evading questions.");
  expect(html).toContain("BBC News");
  expect(html).toContain("2 Dec 2026, 10:51 GMT");
});
