import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { FeedAccount } from "./ConnectorAccounts";
import { ConnectorPermissions } from "./ConnectorPermissions";
import type { ConnectorStatus } from "../types";

vi.mock("../lib/api", () => ({ api: {} }));

const feeds = ["feeds:bbc-tech:read", "feeds:the-hindu:read", "feeds:ars-technica:read"];

it("asks for news as one Mavo News choice, never feed by feed", () => {
  const html = renderToStaticMarkup(<ConnectorPermissions value={feeds} allowed={[...feeds, "github:repo:read"]} onChange={() => undefined} />);
  expect(html.match(/type="checkbox"/g)).toHaveLength(2);  // Mavo News, and GitHub
  expect(html).toContain("Mavo News");
  for (const name of ["BBC", "Hindu", "Ars", "feeds:"]) expect(html).not.toContain(name);
});

it("offers Mavo News by topic in Resources, never the sources behind it", () => {
  const provider = {
    provider: "feeds", name: "Feeds", configured: true, connected: true, email: null, capabilities: [], available_capabilities: [],
    sources: ["bbc-tech", "ars-technica"],
    available_sources: [
      { id: "bbc-tech", name: "BBC · Technology", category: "Technology" },
      { id: "ars-technica", name: "Ars Technica", category: "Technology" },
      { id: "the-hindu", name: "The Hindu · India", category: "News" },
    ],
  } as ConnectorStatus;
  const html = renderToStaticMarkup(<FeedAccount provider={provider} onChanged={() => undefined} />);
  expect(html).toContain("Mavo News");
  expect(html).toContain("1 topic");
  expect(html).toContain("Choose topics");
  for (const name of ["BBC", "Ars Technica", "Hindu", "Public feeds"]) expect(html).not.toContain(name);
});
