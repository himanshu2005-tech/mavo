import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// The person asked: the desktop icon is always the thin "M" on its dark tile. A brand-logo
// change once replaced it with the folded "M" without anyone asking.
it("keeps the desktop icon's thin M, never the brand logo", () => {
  const source = readFileSync(join(__dirname, "StatusOverlay.tsx"), "utf8");
  expect(source).toContain('data-desktop-mark="thin-m"');
  expect(source).toContain("M4.5 19V6.2c0-.5.6-.7.9-.3L12 14.4l6.6-8.5c.3-.4.9-.2.9.3V19");
  expect(source).not.toMatch(/from ['"]\.\.\/components\/MavoMark['"]/);
});

// It vanished in the light theme: the tile took the light surface colour under a white M.
it("keeps the desktop icon's tile dark and its M white, in every theme", () => {
  const css = readFileSync(join(__dirname, "..", "assistant.css"), "utf8");
  expect(css).toContain(":root .status-orb { background: #111113 !important; color: #fff !important; }");
});
