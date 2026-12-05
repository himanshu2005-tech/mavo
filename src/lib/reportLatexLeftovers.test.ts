import { expect, it } from "vitest";
import { normalizeReportMarkup } from "./reportFormat";

it("never shows a LaTeX command: layout becomes a separator, unknown commands keep their words", () => {
  const brief = "\\section*{India}\nKerala University team secures patent for solar hydrogen material \\hfill The Hindu\n\\noindent Security flaw found in Java \\hfill BBC";
  const shown = normalizeReportMarkup(brief);
  expect(shown).toContain("Kerala University team secures patent for solar hydrogen material — The Hindu");
  expect(shown).toContain("Security flaw found in Java — BBC");
  expect(shown).not.toMatch(/\\[a-zA-Z]/);
  expect(normalizeReportMarkup("\\textsc{Kerala} \\underline{\\textsl{news}} \\quad done")).toBe("Kerala news   done");
  expect(normalizeReportMarkup("\\begin{center}Top story\\end{center}")).not.toContain("center");
});

it("leaves math to be drawn and keeps a line break's next word", () => {
  expect(normalizeReportMarkup("Growth was $\\alpha + \\beta$ this year")).toContain("$\\alpha + \\beta$");
  expect(normalizeReportMarkup("\\textbf{One}\\\\Two")).toContain("Two");
});
