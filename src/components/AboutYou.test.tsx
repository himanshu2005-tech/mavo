import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { validOnboarding } from "../lib/onboarding";
import { AboutYou } from "./AboutYou";

it("asks a few basics about the person: name, what they do, how to talk to them", () => {
  const html = renderToStaticMarkup(<AboutYou value={{ name: "", role: "Student", place: "", tone: "", hours: "" }} onChange={() => undefined} />);
  expect(html).toContain("What should Mavo call you?");
  expect(html).toContain("What do you do?");
  expect(html).toContain("How should Mavo talk to you?");
  expect(html).toMatch(/aria-checked="true"[^>]*>Student</);  // a tapped choice shows as chosen
});

it("the setup's question step is a real step", () => {
  expect(validOnboarding({ version: 2, step: "about", revision: 2, completed_at: null })).toBe(true);
});
