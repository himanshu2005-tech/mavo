import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { McpConnectorCards } from "./McpConnectorCards";
import type { ConnectorStatus } from "../types";

const notion: ConnectorStatus = {
  provider: "notion", name: "Notion", kind: "mcp", description: "Search, read and write your Notion pages.", configured: true, connected: false,
  email: null, capabilities: [], available_capabilities: ["notion:read", "notion:write"], needs: "Only workspace members can connect.",
  actions: [{ operation: "notion.search", label: "Search Notion", read_only: true, available: false }, { operation: "notion.create_page", label: "Create a Notion page", read_only: false, available: false }],
};

it("shows each MCP connector with Connect, and its actions listed under Reads and Changes", () => {
  const html = renderToStaticMarkup(<McpConnectorCards initial={[notion]} />);
  expect(html).toContain("Connect Notion");
  expect(html).toContain(">Reads<"); expect(html).toContain("Search Notion");
  expect(html).toContain(">Changes<"); expect(html).toContain("Create a Notion page");
  expect(html).toContain("OAuth"); expect(html).toContain("never sees your password");
});

it("a connected one shows its workspace and Disconnect; one needing setup says why and can't start", () => {
  const on = renderToStaticMarkup(<McpConnectorCards initial={[{ ...notion, connected: true, email: "Asha's Notion" }]} />);
  expect(on).toContain("Connected · Asha&#x27;s Notion"); expect(on).toContain("Disconnect");
  // Not ready for everyone yet: a quiet "Coming soon", no error, no actions, own-app option closed.
  const slack = renderToStaticMarkup(<McpConnectorCards initial={[{ ...notion, provider: "slack", name: "Slack", configured: false, takes_client_id: true, error: "x", setup_needed: "needs an id" }]} />);
  expect(slack).toContain("Coming soon"); expect(slack).not.toContain("Connect Slack");
  expect(slack).not.toContain("mcp-error"); expect(slack).not.toContain("needs an id"); expect(slack).not.toContain("mcp-actions");
  expect(slack).toContain("Use your own Slack app"); expect(slack).not.toMatch(/<details[^>]*open/);
});

const whatsapp: ConnectorStatus = {
  provider: "whatsapp", name: "WhatsApp", kind: "whatsapp", description: "Read the messages you get and send replies, as you.", configured: true, connected: false,
  email: null, capabilities: [], available_capabilities: ["whatsapp:read", "whatsapp:write"], risk: "Accounts that send a lot can be banned.",
  actions: [{ operation: "whatsapp.read_messages", label: "Read messages", read_only: true, available: false }, { operation: "whatsapp.send_message", label: "Send message", read_only: false, available: false }],
};

it("WhatsApp says the ban risk before linking, then shows the QR code and how to scan it", () => {
  const before = renderToStaticMarkup(<McpConnectorCards initial={[whatsapp]} />);
  expect(before).toContain("Connect WhatsApp"); expect(before).toContain("can be banned"); expect(before).not.toContain("OAuth");
  expect(before).toContain(">Changes<"); expect(before).toContain("Send message");
  const scanning = renderToStaticMarkup(<McpConnectorCards initial={[{ ...whatsapp, signing_in: true, qr: "data:image/png;base64,AAA" }]} />);
  expect(scanning).toContain('src="data:image/png;base64,AAA"'); expect(scanning).toContain("Linked devices"); expect(scanning).toContain("Waiting for your phone");
  const linked = renderToStaticMarkup(<McpConnectorCards initial={[{ ...whatsapp, connected: true, online: true, email: "Asha" }]} />);
  expect(linked).toContain("Connected · Asha"); expect(linked).toContain("Disconnect"); expect(linked).not.toContain("mcp-qr");
});
