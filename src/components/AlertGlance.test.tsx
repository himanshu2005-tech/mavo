import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DesktopUpdateCard, isGlance, needsYou } from "./DesktopUpdateCard";
import { glanceOf } from "./Report";
import type { Reminder } from "../types";

const B = "\\";
const DIGEST = [
  "The 15 biggest of 230 stories.",
  "",
  `${B}section{Politics and world}`,
  `${B}begin{tabular}{llll}`,
  `Source & Date & Headline & Summary ${B}${B}`,
  `BBC News & 2 Dec & Obama and Clinton lead tributes after Warren Buffett dies & He died aged 96. ${B}${B}`,
  `NPR & 2 Dec & China and North Korea draw closer & Xi and Kim met. ${B}${B}`,
  `NPR & 2 Dec & MLB locks out its players & Talks stalled. ${B}${B}`,
  `${B}end{tabular}`,
].join("\n");

const alert = (over: Partial<Reminder> = {}): Reminder => ({
  kind: "crew_update", id: "r1", crew_id: "c1", crew_name: "News Pulse Digest", message: DIGEST,
  scheduled_for: new Date().toISOString(), local_date: "2026-12-02", ...over,
});

describe("the desktop alert", () => {
  it("shows a long routine report as a glance: its line, the top story and a count", () => {
    expect(glanceOf(DIGEST)).toMatchObject({ lead: "The 15 biggest of 230 stories.", top: "Obama and Clinton lead tributes after Warren Buffett dies", count: 3, long: true });
    const html = renderToStaticMarkup(<DesktopUpdateCard reminder={alert()} busy={false} onDismiss={() => {}} onOpen={() => {}} onToggleFullScreen={() => {}} />);
    expect(html).toContain("report-glance");
    expect(html).toContain("Read all");
    expect(html).not.toContain("China and North Korea"); // the rest waits inside
  });

  it("shows the whole report once opened to read", () => {
    const html = renderToStaticMarkup(<DesktopUpdateCard reminder={alert()} busy={false} onDismiss={() => {}} onOpen={() => {}} fullScreen onToggleFullScreen={() => {}} />);
    expect(html).not.toContain("report-glance");
    expect(html).toContain("China and North Korea");
  });

  it("keeps a short update whole and an alert that needs the person whole, with a red mark", () => {
    expect(isGlance(alert({ message: "Nothing new since 9am." }))).toBe(false);
    const asking = alert({ waiting: ["a1"] });
    expect(needsYou(asking)).toBe(true);
    expect(isGlance(asking)).toBe(false);
    expect(needsYou(alert())).toBe(false);
    const html = renderToStaticMarkup(<DesktopUpdateCard reminder={alert({ kind: "question", choices: ["Yes", "No"] })} busy={false} onDismiss={() => {}} onOpen={() => {}} />);
    expect(html).toContain('data-needs="you"');
  });
});
