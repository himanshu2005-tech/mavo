import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { AgentRoom } from "./AgentRoom";
import { roomLine, roomOrder, waitingCount } from "./Rooms";
import { Sidebar } from "./Sidebar";
import { clearWorkspace, useAppStore } from "../store/app";

afterEach(clearWorkspace);

const crew = (id: string, extra: Partial<CrewInstance> = {}) => ({
  id, name: id, status: "active", is_running: true, runtime_state: "waiting", trigger_type: "interval", review_interval_minutes: 60,
  template_id: "research", responsibilities: `Job of ${id}`, permissions: [], agents: [], configuration_plan: {}, daily_calls_used: 0, daily_triggers: [], ...extra,
} as unknown as CrewInstance);

const asking = crew("Meeting Desk", { asks: [{ id: "r1", question: "Thursday 2 PM is busy. What should I do?", choices: ["Offer other times", "Decline"] }] });
const credits = crew("Credits Watch", { checkpoint: "Credits left: \\textbf{\\$0.50}\n- Last top-up: Nov 14" });
const draft = crew("Price Watch", { status: "draft" } as Partial<CrewInstance>);

it("puts what needs you first, then the other agents, then drafts", () => {
  const order = roomOrder([credits, asking, draft], []);
  expect(order.needs.map(c => c.id)).toEqual(["Meeting Desk"]);
  expect(order.rest.map(c => c.id)).toEqual(["Credits Watch"]);
  expect(order.drafts.map(c => c.id)).toEqual(["Price Watch"]);
  expect(waitingCount(asking)).toBe(1);
  expect(waitingCount(credits)).toBe(0);
});

it("says in one line what each agent is up to: its question, or what it last found", () => {
  // One word on the left bar: never its report, a time or "waiting for a result".
  expect(roomLine(asking)).toBe("Needs you");
  expect(roomLine(credits)).toBe("Ready");
  expect(roomLine(draft)).toBe("Setting up");
  expect(roomLine(crew("New", {}))).toBe("Ready");
  expect(roomLine(crew("Off", { is_running: false }))).toBe("Stopped");
});

it("the sidebar lists agents by what they need, with a count, and narrows to a search", () => {
  const side = (query = "") => renderToStaticMarkup(<Sidebar place={{ kind: "chat" }} onGo={() => undefined} crews={[credits, asking]} drafts={[]} query={query} onQuery={() => undefined} />);
  const html = side();
  expect(html.indexOf("Needs you")).toBeLessThan(html.indexOf("<b>Meeting Desk</b>"));
  expect(html.indexOf("<b>Meeting Desk</b>")).toBeLessThan(html.indexOf("<b>Credits Watch</b>"));
  expect(html).toContain('aria-label="1 waiting for you"');
  for (const place of ["Chat", "Agents", "What&#x27;s next", "What happened", "Connections", "Action rules", "Library", "Knowledge", "Settings"]) expect(html).toContain(`>${place}<`);
  const narrowed = side("credits");
  expect(narrowed).toContain("<b>Credits Watch</b>");
  expect(narrowed).not.toContain("<b>Meeting Desk</b>");
});

it("an agent's room: its timeline, what waits for you with its answers, and the box last", () => {
  const html = renderToStaticMarkup(<AgentRoom crew={asking} onSettings={() => undefined} />);
  expect(html).toContain("<h2>Meeting Desk</h2>");
  expect(html).toContain('aria-label="It needs you"');
  expect(html).toContain(">Offer other times<");
  expect(html).toContain('aria-label="Its settings"');
  expect(html).not.toContain('Disappearing messages');  // agent chats stay: there is nothing to choose
  expect(html).toContain('aria-label="What it does"');
  expect(html.indexOf("It needs you")).toBeLessThan(html.indexOf('aria-label="Ask Meeting Desk"'));
});

const sidebar = (crews: CrewInstance[], drafts: CrewInstance[] = []) => renderToStaticMarkup(<Sidebar place={{ kind: "chat" }} onGo={() => undefined} crews={crews} drafts={drafts} query="" onQuery={() => undefined} />);

it("is a slim rail with Home first, and lists no sample agents when there are none", () => {
  clearWorkspace();
  const html = sidebar([]);
  expect(html).toContain('class="sidebar rail"');
  expect(html).toContain('title="Home"');
  expect(html).not.toContain("side-agent");
  expect(html).not.toContain("Recent chats");
});

it("keeps saved and pending Mavo conversations out of the sidebar without deleting them", () => {
  clearWorkspace();
  const conversations = [{ id: "real-history-id", title: '<script>Test</script> & a long title', created_at: "2026-11-16T00:00:00Z", updated_at: "2026-11-16T00:00:00Z", messages: [] }];
  useAppStore.setState({ conversations, activeConversationId: 'real-history-id', pendingChatMessages: {'real-history-id':'reply'} });
  const html = sidebar([credits], [draft]);
  expect(html).toContain('<b>Credits Watch</b>');
  expect(html).toContain('<b>Price Watch</b>');
  expect(html).not.toContain('real-history-id');
  expect(html).not.toContain('long title');
  expect(useAppStore.getState().conversations).toEqual(conversations);
  expect(useAppStore.getState().pendingChatMessages['real-history-id']).toBe('reply');
});

it("opens on Mavo's chat: no agent is the current place", () => {
  const html = sidebar([credits, asking]);
  expect(html).toMatch(/aria-current="page"[^>]*title="Chat"/);
  expect(html).not.toMatch(/side-agent[^>]*aria-current/);
});
