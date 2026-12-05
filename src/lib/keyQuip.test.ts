import { expect, it } from "vitest";
import { keyQuip, type KeyState } from "./keyQuip";

it("teases a typed key, tidies a pasted one, and notices half a key", () => {
  let state: KeyState = { typed: 0, pasted: false }, quip: string | null = null;
  for (const v of ["s", "sk", "sk-", "sk-a", "sk-ab", "sk-abc"]) ({ state, quip } = keyQuip(v, "insertText", state));
  expect(quip).toBe("Who in the world types an API key? Paste it.");
  const pasted = keyQuip(" sk-0123456789abcdefghij \n", "insertFromPaste", { typed: 0, pasted: false });
  expect(pasted.clean).toBe("sk-0123456789abcdefghij");
  expect(pasted.quip).toBe("Trimmed the stray spaces. Keys are picky.");
  expect(keyQuip("sk-12", "insertFromPaste", { typed: 0, pasted: false }).quip).toMatch(/short key/);
  expect(keyQuip("sk-0123456789abcdefghijklmn", "insertFromPaste", { typed: 0, pasted: false }).quip).toBeNull();
});
