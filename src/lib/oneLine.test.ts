import { expect, test } from "vitest";
import { oneLine } from "./oneLine";

test("a log squeezed into one line reads as the action in words and what came back", () => {
  const line = oneLine("windows.clean_temp → deleted 27 files · freed 0.00 GB");
  expect(line).not.toContain("windows.clean_temp");
  expect(line).toContain("deleted 27 files");
});

test("a full action log reads as its answer", () => {
  expect(oneLine('gmail.search {"q": "x"}\n→ 3 emails\nfinish\nTwo emails need you.')).toBe("Two emails need you.");
});
