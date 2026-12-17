import { expect, it } from "vitest";
import { limitsLine, sourceOf } from "./gatherLimits";

it("says each source's limits as a person would", () => {
  const g = {
    calendar: { past_days: 0, next_days: 7 }, gmail: { from_address: "boss@example.com", last_hours: 12 },
    whatsapp: { last_hours: 24, chats: ["Mom"], groups: false }, slack: { channel: "general" }, notion: { query: "Roadmap" },
    tasks: { day: "today" },
  };
  expect(limitsLine("calendar", g)).toBe("Today to 7 days ahead");
  expect(limitsLine("gmail", g)).toBe("Last 12 hours · from boss@example.com");
  expect(limitsLine("whatsapp", g)).toBe("Last day · Mom · no groups");
  expect(limitsLine("slack", g)).toBe("#general · yesterday on");
  expect(limitsLine("notion", g)).toBe('"Roadmap"');
  expect(limitsLine("tasks", g)).toBe("Today");
  expect(limitsLine("calendar", { calendar: { next_days: 1 } })).toBe("Today to tomorrow");
  expect(limitsLine("drive", g)).toBeNull();
  expect(sourceOf("google.calendar")).toBe("calendar");
});
