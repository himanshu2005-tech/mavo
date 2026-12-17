import { describe, expect, it } from "vitest";
import { normalizeReportMarkup } from "./reportFormat";

// A real answer (the five latest emails, sent to WhatsApp): each line opened with a spaced line
// break, "\\[0.5em]", whose "\[" was read as an equation that never closed. All of it showed raw.
const SENT = String.raw`Summary of 5 most recent emails sent to \textbf{918121032754} on WhatsApp.
\\[0.5em] \textbf{1. AIRouter Team} \- Your AIRouter credits are running low \- Sun, 13 Dec 2026 04:30 IST \\[0.5em] \textbf{2. Team Unstop} \- Earn INR 50k per month! \- Sun, 13 Dec 2026 09:44 IST \\[0.5em] \begin{itemize}`;

describe("no LaTeX reaches the person", () => {
  it("turns spaced line breaks and soft hyphens into plain text", () => {
    const out = normalizeReportMarkup(SENT);
    expect(out).not.toMatch(/\\(?:textbf|begin|\[|-)|\[0\.5em\]/);
    expect(out).toContain("**1. AIRouter Team** - Your AIRouter credits are running low");
    expect(out.split("\n").filter(l => l.includes("**")).length).toBeGreaterThanOrEqual(3);
  });

  it("still draws a real display equation", () => {
    expect(normalizeReportMarkup(String.raw`Area: \[ \pi r^2 \]`)).toContain(String.raw`\[ \pi r^2 \]`);
  });
});

describe("one-line lists", () => {
  it("show no LaTeX or Markdown marks", async () => {
    const { oneLine } = await import("./oneLine");
    const line = oneLine(String.raw`Here are your emails:\\[0.5em] \textbf{1. AIRouter} \- credits low`);
    expect(line).not.toMatch(/\\/);
    expect(line).toContain("1. AIRouter - credits low");
    expect(oneLine("## **3 open** roles")).toBe("3 open roles");
    expect(oneLine("[Open](https://x.com) the portal")).toBe("Open the portal");
  });
});
