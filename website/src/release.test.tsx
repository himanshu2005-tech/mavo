import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Download, WorkspacePreview } from "./App";
import { Privacy } from "./Privacy";
import { REPOSITORY, windowsRelease } from "./release";

const data = () => ({ version: "0.1.0", asset: { tag: "v0.1.0", fileName: "Mavo_0.1.0_x64-setup.exe", url: `${REPOSITORY}/releases/download/v0.1.0/Mavo_0.1.0_x64-setup.exe`, sha256: "a".repeat(64), sizeBytes: 104857600, signatureStatus: "Valid", publisher: "CN=Fixture Publisher" } });

it("only enables the installer path when the complete checked manifest is present", () => {
  const release = windowsRelease(data());
  expect(release?.version).toBe("0.1.0");
  const html = renderToStaticMarkup(<Download release={release} />);
  expect(html).toContain("Download for Windows");
  expect(html).toContain("100.0 MB");
  expect(html).toContain("Fixture Publisher");
  expect(html).toContain("SHA-256");
});

it.each([null, {}, { version: "0.1.0", asset: null }])("has no pretend installer for absent metadata %j", value => {
  expect(windowsRelease(value)).toBeNull();
  const html = renderToStaticMarkup(<Download release={null} />);
  expect(html).toContain("hasn’t been published yet");
  expect(html).not.toContain("/releases/download/");
});

it.each([
  ["url", "javascript:alert(1)"], ["url", "http://github.com/a.exe"], ["url", "https://attacker.example/setup.exe"],
  ["url", `${REPOSITORY}/releases/download/v0.1.0/Mavo_0.1.0_x64-setup.exe?redirect=bad`],
  ["tag", "v0.2.0"], ["fileName", "Mavo_arm64.exe"], ["sha256", "unchecked"], ["sizeBytes", -1], ["sizeBytes", 0], ["sizeBytes", 0.5], ["sizeBytes", Infinity],
  ["signatureStatus", "NotSigned"], ["signatureStatus", "UnknownError"], ["publisher", ""], ["publisher", "   "],
])("rejects unsafe or incomplete release field %s=%j", (field, value) => {
  const invalid = data();
  Object.assign(invalid.asset, { [field as string]: value });
  expect(windowsRelease(invalid)).toBeNull();
});

it("labels its workspace as an illustration and exposes accessible example tabs", () => {
  const html = renderToStaticMarkup(<WorkspacePreview />);
  expect(html).toContain("Illustration · not a live session");
  expect(html).toContain('role="tablist"');
  expect(html).toContain('aria-selected="true"');
  expect(html).toContain('role="tabpanel"');
});

it("publishes the contact and complete desktop privacy notice without signing in", () => {
  const html = renderToStaticMarkup(<Privacy />);
  expect(html).toContain("hello.mavodev@gmail.com");
  expect(html).toContain("not an encrypted vault");
  expect(html).toContain("Contact and updates");
  expect(html).not.toContain("dangerouslySetInnerHTML");
});

it("explains Mavo Core, agents, Crews, connections and keys on the front page", async () => {
  const { Terms, TERMS } = await import("./App");
  const html = renderToStaticMarkup(<Terms />);
  for (const [term] of TERMS) expect(html).toContain(`<dt>${term}</dt>`);
  expect(html).toContain("The assistant you talk to.");
  expect(html).toContain("A team of agents for one responsibility.");
});
