import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { FIRST_JOBS, FirstJob, GreetingPreview, greeting, knownTags } from "./SetupLive";

const blank = { name: "", role: "", place: "", tone: "", hours: "", language: "" };

it("the greeting follows the name and the tone as they are chosen", () => {
  expect(greeting(blank)).toBe("Hi there! Good to meet you. What can I look after for you today?");
  expect(greeting({ ...blank, name: "Asha", tone: "Short and direct" })).toBe("Hi Asha. What needs doing?");
  expect(greeting({ ...blank, name: "Asha", tone: "Detailed" }, 9)).toMatch(/^Good morning, Asha\./);
  expect(greeting({ ...blank, name: "Asha", tone: "Detailed" }, 20)).toMatch(/^Good evening, Asha\./);
});

it("what Mavo will remember shows as tags, English left out", () => {
  expect(knownTags({ ...blank, role: "Student", place: "Pune", hours: "9 to 4", language: "English" })).toEqual(["Student", "In Pune", "Busy: 9 to 4"]);
  expect(knownTags({ ...blank, language: "Hindi" })).toEqual(["Replies in Hindi"]);
  const html = renderToStaticMarkup(<GreetingPreview about={{ ...blank, name: "Asha", role: "Student" }} />);
  expect(html).toContain("Hi Asha!");
  expect(html).toContain("Student");
  expect(renderToStaticMarkup(<GreetingPreview about={blank} />)).not.toContain("setup-preview-tags");
});

it("a first job picked shows as chosen, and its words are in the box", () => {
  const html = renderToStaticMarkup(<FirstJob value={FIRST_JOBS[0].ask} onChange={() => undefined} />);
  expect(html).toContain('aria-checked="true"');
  expect(html).toContain(FIRST_JOBS[0].ask);
  expect(renderToStaticMarkup(<FirstJob value="" onChange={() => undefined} />)).not.toContain('aria-checked="true"');
});
