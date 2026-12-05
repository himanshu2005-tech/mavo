import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { AgentRoom } from "./AgentRoom";
import { Rooms, roomLine, roomOrder, waitingCount } from "./Rooms";
import { clearWorkspace, useAppStore } from "../store/app";

afterEach(clearWorkspace);
const railOf = (html: string) => html.match(/<nav class="rooms-rail"[^>]*>([\s\S]*?)<\/nav>/)?.[1] ?? '';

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

it("lists only agents by what they need, with a count and the map one press away", () => {
  const html = renderToStaticMarkup(<Rooms crews={[credits, asking]} drafts={[]} onOverview={() => undefined} />);
  expect(railOf(html)).not.toContain("room-mavo");
  expect(railOf(html)).not.toContain("<b>Mavo</b>");
  expect(html.indexOf("Needs you")).toBeLessThan(html.indexOf("<b>Meeting Desk</b>"));
  expect(html.indexOf("<b>Meeting Desk</b>")).toBeLessThan(html.indexOf("<b>Credits Watch</b>"));
  expect(html).toContain('aria-label="1 waiting for you"');
  expect(html).toContain(">Map<");
  const narrowed = renderToStaticMarkup(<Rooms crews={[credits, asking]} drafts={[]} onOverview={() => undefined} query="credits" />);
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

it("offers sidebar collapse and an honest empty state without sample agents", () => {
  clearWorkspace();
  const html = renderToStaticMarkup(<Rooms crews={[]} drafts={[]} onOverview={() => undefined} />);
  expect(html).toContain('aria-label="Collapse sidebar"');
  expect(html).toContain('aria-controls="workspace-room-list"');
  expect(html).toContain('id="workspace-room-list"');
  expect(html).toContain("Zip. Nada.");
  expect(html).not.toContain("Recent chats");
});

it("keeps saved and pending Mavo conversations out of the sidebar without deleting them", () => {
  clearWorkspace();
  const conversations = [{ id: "real-history-id", title: '<script>Test</script> & a long title', created_at: "2026-11-16T00:00:00Z", updated_at: "2026-11-16T00:00:00Z", messages: [] }];
  useAppStore.setState({ conversations, activeConversationId: 'real-history-id', pendingChatMessages: {'real-history-id':'reply'} });
  const html = renderToStaticMarkup(<Rooms crews={[credits]} drafts={[draft]} onOverview={() => undefined} />);
  const rail = railOf(html);
  expect(rail).toContain('<b>Credits Watch</b>');
  expect(rail).toContain('<b>Price Watch</b>');
  expect(rail).not.toContain('room-recent');
  expect(rail).not.toContain('Recent chats');
  expect(rail).not.toContain('real-history-id');
  expect(rail).not.toContain('long title');
  expect(useAppStore.getState().conversations).toEqual(conversations);
  expect(useAppStore.getState().pendingChatMessages['real-history-id']).toBe('reply');
});

it("opens on Mavo's chat, never on the agent that was open last time", () => {
  try { globalThis.localStorage?.setItem("mavo-room", "Credits Watch"); } catch { /* no storage in tests */ }
  const html = renderToStaticMarkup(<Rooms crews={[credits, asking]} drafts={[]} onOverview={() => undefined} />);
  expect(html).not.toMatch(/aria-current="true"[^>]*aria-label="Credits Watch/);
  expect(html).not.toMatch(/room-row[^>]*aria-current="true"/);  // no agent row is the open one
});
