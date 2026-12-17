import { expect, it } from "vitest";
import { firstLine } from "../pages/StatusOverlay";
import { crownLine } from "./CrownAlert";

const LOG = 'windows.clean_temp {"older_than_days": 1, "empty_recycle_bin": false}\n→ deleted 756 files · freed 0.03 GB\ndevice.storage {"drive": "C:"}\n→ 10.28 GB free of 230.9 GB';

it("the strip, Missed list and top alert say a step log in words, never its tags", () => {
  for (const line of [firstLine(LOG), crownLine(LOG)]) {
    expect(line).toBe("Delete old temp files · deleted 756 files · freed 0.03 GB");
    expect(line).not.toMatch(/[{}]|windows\./);
  }
  expect(firstLine(String.raw`\textbf{3 open} roles\\[0.5em] more`)).toBe("3 open roles more");
  expect(firstLine("## **Plan** for today")).toBe("Plan for today");
});
