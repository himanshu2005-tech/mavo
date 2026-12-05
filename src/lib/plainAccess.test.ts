import { expect, it } from "vitest";
import { groupedAccess, plainAccess, plainAccessText } from "./plainAccess";

it("says each access in everyday words, never its code", () => {
  expect(plainAccess("feeds:ars-technica:read")).toBe("Read Mavo News");
  expect(plainAccess("google:gmail:body")).toBe("Read your emails");
  expect(plainAccess("calendar:read")).toBe("See your calendar");
  expect(plainAccess("github:repo:read")).toBe("See your GitHub projects");
  expect(plainAccess("notifications:show")).toBe("Send you alerts");
  expect(plainAccess("action:browser.open")).toBe("Open web pages");
  for (const code of ["feeds:x-y:read", "github:new:thing", "action:odd.op", "something:new"]) {
    expect(plainAccess(code)).not.toMatch(/:/);
  }
});

it("shows every news source as one Mavo News entry", () => {
  expect(groupedAccess(["feeds:bbc-tech:read", "notifications:show", "feeds:the-hindu:read", "feeds:npr:read"]).map(plainAccess))
    .toEqual(["Read Mavo News", "Send you alerts"]);
});

it("rewrites codes inside a message", () => {
  expect(plainAccessText("Allow gmail:read")).toBe("Let it see who emailed you and the subject");
  expect(plainAccessText("Reader needs access: feeds:bbc-tech:read")).toBe("Reader needs access: read Mavo News");
  expect(plainAccessText("Allow desktop updates")).toBe("Allow desktop updates");
  expect(plainAccessText("Open https://example.com:8080/x")).toBe("Open https://example.com:8080/x");
});
