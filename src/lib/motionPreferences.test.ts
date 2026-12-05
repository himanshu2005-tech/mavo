import { expect, it, vi } from "vitest";
import { DEFAULT_MOTION, motionEnabled, parseMotionPreferences, setMotionPreferences, useMotionPreferences } from "./motionPreferences";

it.each([null, "", "broken json", "null", "false", "123", '"text"', "x".repeat(2048)])("uses safe defaults for missing/corrupt motion preferences: %s", raw => {
  expect(parseMotionPreferences(raw)).toEqual(DEFAULT_MOTION);
});

it("validates every setting and ignores unknown fields", () => {
  expect(parseMotionPreferences(JSON.stringify({ mode: "off", pace: "calm", typing: false, replies: false, message: "must never persist" }))).toEqual({ mode: "off", pace: "calm", typing: false, replies: false });
  expect(parseMotionPreferences(JSON.stringify({ mode: "unrestricted", pace: 0, typing: "false", replies: 4 }))).toEqual(DEFAULT_MOTION);
});

it("gives both the user's Off preference and the Windows reduced-motion setting priority", () => {
  expect(motionEnabled({ ...DEFAULT_MOTION }, false)).toBe(true);
  expect(motionEnabled({ ...DEFAULT_MOTION, mode: "off" }, false)).toBe(false);
  expect(motionEnabled({ ...DEFAULT_MOTION }, true)).toBe(false);
  expect(motionEnabled({ ...DEFAULT_MOTION, mode: "off" }, true)).toBe(false);
});

it("applies settings and reports unavailable storage instead of crashing or pretending to save", () => {
  vi.stubGlobal("localStorage", { setItem() { throw Error("Storage unavailable"); } });
  try {
    expect(() => setMotionPreferences({ mode: "off" })).not.toThrow();
    expect(useMotionPreferences.getState().preferences.mode).toBe("off");
    expect(useMotionPreferences.getState().storageError).toContain("could not be saved");
  } finally { vi.unstubAllGlobals(); useMotionPreferences.setState({ preferences: { ...DEFAULT_MOTION }, systemReduced: false, storageError: null }); }
});
