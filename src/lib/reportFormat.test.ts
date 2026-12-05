import { expect, it } from "vitest";
import { normalizeReportMarkup, unescaped } from "./reportFormat";

it("says a sentence wrapped as math as its words, and leaves real math alone", async () => {
  const { wordsNotMath } = await import("./reportFormat");
  expect(wordsNotMath(String.raw`$\text{I'll confirm Friday, 4:45 PM.}$`)).toBe("I'll confirm Friday, 4:45 PM.");
  expect(wordsNotMath(String.raw`Area $x^2$ and $\textbf{Bold}$`)).toBe("Area $x^2$ and Bold");
});

it("keeps the words after a line break or quote a model escaped twice", () => {
  const garbled = String.raw`I'll hold off.\n\nYugaYatra Retail: shortlisted. It says \"Friday works\".\n\nNothing else needs action.`;
  expect(unescaped(garbled)).toBe(`I'll hold off.\n\nYugaYatra Retail: shortlisted. It says "Friday works".\n\nNothing else needs action.`);
  const shown = normalizeReportMarkup(garbled);
  expect(shown).toContain("YugaYatra Retail");
  expect(shown).toContain("Nothing else needs action");
  expect(unescaped(String.raw`one \newline two`)).toBe(String.raw`one \newline two`);
});
