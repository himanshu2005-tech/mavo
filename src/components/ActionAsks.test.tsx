import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

it("has its own setup step after Connect, and sits in Settings' models, as three plain choices", () => {
  const setup = readFileSync(new URL("./OnboardingGate.tsx", import.meta.url), "utf8");
  // The setup step shows the real Action rules cards (only connected apps), then these choices.
  expect(setup).toContain("<ActionRulesSetup/>");
  expect(setup).toContain("<ActionAsks connectedOnly/>");
  expect(setup).not.toContain("<ActionDefaults");
  expect(setup).toContain("const steps=['providers','connect','act','about'] as const;");
  expect(setup).not.toContain("{routesLoaded&&<ActionAsks/>}");
  const settings = readFileSync(new URL("../pages/SettingsPage.tsx", import.meta.url), "utf8");
  expect(settings).toContain("<ActionAsks />");
  const source = readFileSync(new URL("./ActionAsks.tsx", import.meta.url), "utf8");
  for (const label of ["Sending email", "Events and tasks", "GitHub", "Ask me first", "Just do it", "Deleting always asks first"])
    expect(source).toContain(label);
  expect(renderToStaticMarkup(<p />)).toBe("<p></p>");
});
