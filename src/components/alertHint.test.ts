import { expect, it } from "vitest";
import { alertHint } from "./CrewSetupCard";

it("says plainly when desktop alerts come: at once, in Mavo's summary, or not at all", () => {
  expect(alertHint(true, "now")).toContain("as soon as it is ready");
  const held = alertHint(true, "summary");
  expect(held).toContain("wait for Mavo's summary");
  expect(held).toContain("every 30 minutes by default");
  expect(held).toContain("Questions and problems still come at once");
  expect(alertHint(false, "now")).toContain("nothing pops up");
});
