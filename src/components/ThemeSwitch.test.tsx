import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

it("is on setup's first screen, beside the privacy link, and uses the shared theme", () => {
  const setup = readFileSync(new URL("./OnboardingGate.tsx", import.meta.url), "utf8");
  expect(setup).toContain('<div className="ob-rail-foot"><ThemeSwitch /><PrivacyPolicyLink /></div>');
  const source = readFileSync(new URL("./ThemeSwitch.tsx", import.meta.url), "utf8");
  expect(source).toContain("useTheme()");
  for (const label of ["Match Windows", "Light", "Dark"]) expect(source).toContain(label);
});

it("opens setup on a welcome that says what Mavo is, with the theme switch and Get started", () => {
  const setup = readFileSync(new URL("./OnboardingGate.tsx", import.meta.url), "utf8");
  expect(setup).toContain("if(state?.step==='welcome')return <main className=\"ob-welcome\"");
  for (const words of ["Welcome to Mavo", "Talk to Mavo Core", "Agents do the jobs", "You stay in charge", "Get started", "<ThemeSwitch />"])
    expect(setup).toContain(words);
});
