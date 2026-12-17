import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { DriveBot, grantLine, siteOf } from "./DriveBot";

it("finds the site an agent's job names", () => {
  expect(siteOf("Every 3 hours, open https://airouter.in/settings, read it.")).toBe("https://airouter.in/settings");
  expect(siteOf("Open and read airouter.in for the balance")).toBe("https://airouter.in");
  expect(siteOf("Summarise my mail")).toBe("");
});

it("starts on Record, with Just read it once a page is open", () => {
  const waiting = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "AirRouter Credit Monitor", page: null }} onDone={() => {}} />);
  expect(waiting).toContain("Start recording");
  expect(waiting).toContain('data-stage="1"');
  expect(waiting).toContain("Open the page in Mavo&#x27;s browser");
  expect(waiting).toMatch(/title="Open a page first"[^>]*>Just read it/);
  const ready = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "AirRouter Credit Monitor", page: { url: "https://www.airouter.in/settings/credits", title: "Credits · AIRouter" } }} onDone={() => {}} />);
  expect(ready).toContain("You&#x27;re on: Credits · AIRouter");
  expect(ready).toContain('title="Read airouter.in without recording"');
});

it("while recording, shows each click and page to read as it is made, with Read this page and Finish", () => {
  const on = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: { url: "https://www.airouter.in/settings", title: "Settings" }, recording: true, steps: 2, reads: 1, recent: ["Click “Settings”", "Read this page: Usage", "Click “Credits”"] }} onDone={() => {}} />);
  expect(on).toContain('data-stage="2"');
  expect(on).toContain("2 clicks · 1 page to read");
  expect(on).toMatch(/<li[^>]*data-read="true"[^>]*>.*Read this page: Usage<\/li>/);
  expect(on).toContain('title="Read airouter.in on the way, then keep going"');
  expect(on).toContain(">Finish<");
  const none = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: null, recording: true, steps: 0 }} onDone={() => {}} />);
  expect(none).toContain("Never passwords");
  expect(none).toMatch(/<button[^>]*class="drive-read"[^>]*disabled/);
});

it("shows the recorded steps back to save or not, with what saving allows", () => {
  const html = renderToStaticMarkup(<DriveBot driving={{ crew_id: "c", name: "Credit Monitor", page: { url: "https://www.airouter.in/settings/credits", title: "Credits" } }} onDone={() => {}}
    initial={{ steps: ["Open airouter.in", "Click “Settings”", "Click “Credits”", "Read this page: Credits"], needs: ["browser.click"] }} />);
  expect(html).toContain("will repeat these steps on every run");
  expect(html).toMatch(/<li[^>]*>Click “Credits”<\/li>/);
  expect(html).toContain('data-stage="3"');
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
