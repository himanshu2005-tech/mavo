import { expect, it } from "vitest";
import { keyHelp } from "./SettingsPage";

it("says what a key is, where to get it, where Mavo keeps it and who pays, for each cloud provider", () => {
  for (const provider of ["openai", "anthropic", "openrouter", "airouter"] as const) {
    const help = keyHelp(provider);
    expect(help).toMatch(/^A key is like a password from /);
    expect(help).toContain("Get one from ");
    expect(help).toContain("keeps it locked on this PC");
    expect(help).toMatch(/bills you for what you use\.$/);
  }
  expect(keyHelp("openai")).toContain("only sends it to OpenAI");
});

it("tells Ollama users no key is needed", () => {
  expect(keyHelp("ollama")).toContain("you need no key");
});
