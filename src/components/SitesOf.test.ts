import { describe, expect, it } from "vitest";
import { sitesOf } from "./CrewSetupCard";

const browse = (domains: string[]) => [{ operation: "browser.open", domains }] as never;

describe("the sites a setup card offers to sign in to", () => {
  it("never offers the any-site wildcard", () => {
    // Daily Job Radar: "Sign in to *".
    expect(sitesOf("I'll read Resume-5.pdf and search broadly across public websites.", browse(["html.duckduckgo.com", "*"]))).toEqual([]);
  });
  it("offers each real site, from its access and from its job", () => {
    expect(sitesOf("Check linkedin.com and https://www.naukri.com/jobs daily.", browse(["*.indeed.com", "*"])))
      .toEqual(["indeed.com", "linkedin.com", "naukri.com"]);
  });
});
