import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { DriveBot, grantLine, siteOf } from "./DriveBot";

it("finds the site an agent's job names", () => {
  expect(siteOf("Every 3 hours, open https://airouter.in/settings, read it.")).toBe("https://airouter.in/settings");
  expect(siteOf("Open and read airouter.in for the balance")).toBe("https://airouter.in");
  expect(siteOf("Summarise my mail")).toBe("");
});

it("waits for a page, then offers Read on exactly that page", () => {
  const waiting = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "AirRouter Credit Monitor", page: null }} onDone={() => {}} />);
  expect(waiting).toContain("Go to the page you want read");
  expect(waiting).toMatch(/<button[^>]*class="drive-read"[^>]*disabled/);
  const ready = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "AirRouter Credit Monitor", page: { url: "https://www.airouter.in/settings/credits", title: "Credits · AIRouter" } }} onDone={() => {}} />);
  expect(ready).toContain("You&#x27;re on: Credits · AIRouter");
  expect(ready).toContain('title="Read airouter.in"');
  expect(ready).not.toMatch(/class="drive-read"[^>]*disabled/);
});

it("offers to record the steps, and says so while recording", () => {
  const off = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: null }} onDone={() => {}} />);
  expect(off).toMatch(/role="switch" aria-checked="false" aria-label="Record your clicks"/);
  expect(off).toContain("Never passwords");
  const on = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: { url: "https://www.airouter.in/settings", title: "Settings" }, recording: true, steps: 2 }} onDone={() => {}} />);
  expect(on).toContain("Recording · 2 steps so far");
  expect(on).toMatch(/aria-checked="true"/);
});

it("shows the recorded steps back to save or not, with what saving allows", () => {
  const html = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: { url: "https://www.airouter.in/settings/credits", title: "Credits" } }} onDone={() => {}}
    initial={{ steps: ["Open airouter.in", "Click “Settings”", "Click “Credits”", "Read this page: Credits"], needs: ["browser.click"] }} />);
  expect(html).toContain("will repeat these steps on every run");
  expect(html).toContain("<li>Click “Credits”</li>");
  expect(html).toContain("Save steps");
  expect(html).toContain("Don’t save");
  expect(html).toContain("Saving lets it click on airouter.in, only where you did.");
});

it("names what saving allows in one line", () => {
  expect(grantLine(["browser.click", "browser.fill"], "https://app.example.com/x")).toBe("Saving lets it click and type on app.example.com, only where you did.");
  expect(grantLine([], "https://a.com")).toBe("");
});

it("shows an agent's saved steps in its room, with Forget", async () => {
  const { ShownStepsLine } = await import("./ShownStepsLine");
  const html = renderToStaticMarkup(<ShownStepsLine crewId="c" initial={["Open airouter.in", "Click “Credits”", "Read this page"]} />);
  expect(html).toContain("Open airouter.in → Click “Credits” → Read this page");
  expect(html).toContain(">Forget<");
  expect(renderToStaticMarkup(<ShownStepsLine crewId="c" initial={[]} />)).toBe("");
});
