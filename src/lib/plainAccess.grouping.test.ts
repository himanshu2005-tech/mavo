import { expect, it } from "vitest";
import { groupedAccess, plainAccess } from "./plainAccess";

it("lists every news feed as one Read Mavo News line, never once per feed", () => {
  const codes = ["notifications:show", ...["bbc-world", "npr", "verge", "the-hindu"].map(f => `feeds:${f}:read`)];
  const lines = groupedAccess(codes).map(plainAccess);
  expect(lines.filter(l => l === "Read Mavo News")).toHaveLength(1);
  expect(lines).toEqual(["Send you alerts", "Read Mavo News"]);
});
