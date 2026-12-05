import { expect, it, vi } from "vitest";
import { insertedLetters } from "./letterFormation";

it.each([
  ["Hel", "Hell", { start: 3, end: 4 }],
  ["Helo", "Hello", { start: 3, end: 4 }],
  ["cat", "cot", { start: 1, end: 2 }],
  ["e", "e\u0301", { start: 0, end: 2 }],
  ["", "👩‍💻", { start: 0, end: 5 }],
  ["😀", "😃", { start: 0, end: 2 }],
])("finds a whole inserted grapheme in %s -> %s", (before, after, range) => {
  expect(insertedLetters(before, after, "insertText", false)).toEqual(range);
});

it.each(["deleteContentBackward", "historyUndo", "historyRedo", "insertFromPaste", "insertCompositionText", "insertLineBreak", ""])('leaves native %s operations unanimated', type => {
  expect(insertedLetters("a", "abc", type, false)).toBeNull();
});

it("does not animate deletions, composition, bulk insertion or contextual shaping", () => {
  expect(insertedLetters("abc", "ab", "insertText", false)).toBeNull();
  expect(insertedLetters("a", "abc", "insertText", true)).toBeNull();
  expect(insertedLetters("", "a".repeat(100), "insertText", false)).toBeNull();
  expect(insertedLetters("", "నమస్తే", "insertText", false)).toBeNull();
  expect(insertedLetters("", "مرحبا", "insertText", false)).toBeNull();
});

it("degrades to immediate rendering without a grapheme segmenter", () => {
  vi.stubGlobal("Intl", { Segmenter: undefined });
  try { expect(insertedLetters("a", "ab", "insertText", false)).toBeNull(); }
  finally { vi.unstubAllGlobals(); }
});

it("locates repeated letters at the real cursor instead of animating a later identical letter", () => {
  expect(insertedLetters("aaa", "aaaa", "insertText", false, 1)).toEqual({ start: 0, end: 1 });
  expect(insertedLetters("aaa", "aaaa", "insertText", false, 2)).toEqual({ start: 1, end: 2 });
});
