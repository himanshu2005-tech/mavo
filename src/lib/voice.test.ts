import { expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
import { pickVoice } from "./voice";
import { spokenText } from "./reportFormat";
import { voiceList } from "../components/VoiceChoice";

const voices = [
  { name: "Microsoft David - English (United States)", lang: "en-US" },
  { name: "Microsoft Hemant - Hindi (India)", lang: "hi-IN" },
  { name: "Microsoft Aria Online (Natural) - English (United States)", lang: "en-US" },
];

it("reads in the chosen Windows voice, else its most natural English one", () => {
  expect(pickVoice(voices, "")?.name).toContain("Aria");
  expect(pickVoice(voices, "Microsoft David - English (United States)")?.name).toContain("David");
  expect(pickVoice(voices, "gone")?.name).toContain("Aria");
  expect(pickVoice([], "")).toBeUndefined();
});

it("lists natural-sounding English voices first", () => {
  expect(voiceList(voices).map(v => [v.name.split(" ")[1], v.natural])).toEqual([["Aria", true], ["David", false]]);
});

it("reads an alert's words, never its marks or links", () => {
  expect(spokenText(String.raw`Rahul said \textbf{yes}: https://example.com/x **today**`)).toBe("Rahul said yes: a link today");
});
