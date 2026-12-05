// Isolated visual/interaction fixture. Never imported by the desktop entry point.
import React from "react";
import { createRoot, type Root } from "react-dom/client";
import { MotionProvider } from "../src/components/MotionProvider";
import { MotionSettings } from "../src/components/MotionSettings";
import { TypedText } from "../src/components/TypedText";
import { startMotionPreferences, setMotionPreferences, useMotionPreferences } from "../src/lib/motionPreferences";
import { Home } from "../src/pages/Home";
import { api } from "../src/lib/api";
import { clearWorkspace, useAppStore } from "../src/store/app";
import type { Conversation, CrewInstance } from "../src/types";

let root: Root | null = null;
export function unmountWorkspace() { root?.unmount(); root = null; document.getElementById('workspace-probe')?.remove(); }
export const attempted: string[] = [];
const date = "2026-11-16T08:00:00Z";

export function crewFixture(id: string, state: "waiting" | "running" | "needs_input" | "stopped" = "waiting"): CrewInstance {
  return { id, name: id, template_id: "research", status: "active", is_running: state !== "stopped", runtime_state: state === "stopped" ? "idle" : state,
    responsibilities: "A UI test only; no automation runs.", resources: [], permissions: [], agents: [], configuration_plan: null, daily_triggers: [], trigger_type: "interval",
    review_interval_minutes: 60, daily_calls_used: 0, asks: [], checkpoint: "A visual fixture, not a real result.", question: state === "needs_input" ? "Which source should I use?" : null } as unknown as CrewInstance;
}

export function mountWorkspace({ history = false, count = 0, offline = false, slow = false, map = false }: { history?: boolean; count?: number; offline?: boolean; slow?: boolean; map?: boolean } = {}) {
  startMotionPreferences();
  root?.unmount();
  root = null;
  clearWorkspace();
  attempted.length = 0;
  localStorage.removeItem("mavo-room"); localStorage.setItem("mavo-view", map ? "map" : "rooms");
  const conversations: Conversation[] = history ? [
    { id: "planning", title: "Plan the week ahead", created_at: date, updated_at: date, messages: [{ id: "u1", role: "user", content: "Help me plan tomorrow. I go to the gym at 7.", created_at: date }, { id: "a1", role: "assistant", content: "I can help you make a plan. Should I read your calendar, or would you prefer to tell me what is already scheduled?", created_at: date }] },
    { id: "research", title: "Research notes — " + "A very long conversation title ".repeat(10), created_at: date, updated_at: date, messages: [{ id: "u2", role: "user", content: "A separate saved conversation.", created_at: date }] },
  ] : [];
  const names = ["Morning Brief", "Reading Desk", "Calendar Companion", "Storage Watch"];
  const states = ["waiting", "running", "needs_input", "stopped"] as const;
  const crews = Array.from({ length: count }, (_, i) => crewFixture(i < names.length ? names[i] : `Research agent ${i} — ${"long name ".repeat(8)}`, states[i % 4]));
  // Fail closed for any unanticipated API use. Browser QA also aborts every network API call.
  for (const key of Object.keys(api)) (api as unknown as Record<string, unknown>)[key] = async () => { attempted.push(key); throw Error(`Unexpected fixture operation: ${key}`); };
  api.routes = async () => [];
  api.pool = async () => ({ resources: [], community: [], playbooks: [] });
  api.tasks = async () => [];
  api.agentMessages = async () => [];
  api.googleStatus = async () => ({ name: null, connected: false } as unknown as Awaited<ReturnType<typeof api.googleStatus>>);
  api.memory = async () => [];
  api.crew = async () => crews;
  api.crewDrafts = async () => [];
  api.orchestrationEvents = async () => [];
  api.coreConversations = async () => slow ? await new Promise<Conversation[]>(() => {}) : conversations;
  api.coreStatus = async () => ({ configured: true, connected: !offline, provider: "Mavo Core", model: null, error: offline ? "Assistant service is unavailable. Your saved work is unchanged." : null });
  api.createCoreConversation = async () => { const chat = { id: "created-in-fixture", title: "New chat", messages: [], created_at: date, updated_at: date }; conversations.unshift(chat); return chat; };
  api.crewRuns = async () => [];
  api.crewAsks = async () => [];
  api.chatRetention = async () => ({hours:24});
  api.crewTasks = async () => [];
  api.toolTags = async () => ({ tags: [] });
  api.recipe = async () => ({ steps: [], links: [], problem: null } as unknown as Awaited<ReturnType<typeof api.recipe>>);
  useAppStore.setState({ crew: crews, conversations, activeConversationId: conversations[0]?.id ?? null, status: { service: "mavo", version: "fixture", database: "connected", providers: [] }, page: "home" });
  let host = document.getElementById("workspace-probe");
  if (!host) { host = document.createElement("div"); host.id = "workspace-probe"; host.style.cssText = "position:fixed;inset:0;z-index:1;"; document.body.append(host); }
  host.className = "app-shell";
  root = createRoot(host);
  root.render(<MotionProvider><Home previewTasks={[]} /></MotionProvider>);
}

let controls: Root | null = null;
export function showMotionControls() {
  controls?.unmount();
  let host = document.getElementById("motion-controls-probe");
  if (!host) { host = document.createElement("div"); host.id = "motion-controls-probe"; host.style.cssText = "position:fixed;z-index:99999;left:24px;right:24px;top:80px;max-width:640px;background:var(--background);"; document.body.append(host); }
  host.className = "app-shell";
  controls = createRoot(host);
  controls.render(<MotionProvider><MotionSettings /></MotionProvider>);
}
export function hideMotionControls() { controls?.unmount(); controls = null; document.getElementById("motion-controls-probe")?.remove(); }
export function motionState() { return useMotionPreferences.getState(); }
export function changeMotion(change: Parameters<typeof setMotionPreferences>[0]) { setMotionPreferences(change); }
export function showReply() {
  controls?.unmount();
  let host = document.getElementById("motion-controls-probe");
  if (!host) { host = document.createElement("div"); host.id = "motion-controls-probe"; document.body.append(host); }
  controls = createRoot(host);
  controls.render(<div id="reply-motion-probe"><TypedText text={"A complete, accessible reply. ".repeat(10)} animate /></div>);
}

export function snapshot() { const state = useAppStore.getState(); return { input: state.chatInputs[state.activeConversationId ?? "new"] ?? "", activeConversationId: state.activeConversationId, page: state.page, attempted }; }
export function setPending() { const s = useAppStore.getState(); const key = s.activeConversationId ?? "new"; useAppStore.setState({ pendingChatMessages: { [key]: "Preparing the next step" } }); }
export function setFailure() { const s = useAppStore.getState(); const key = s.activeConversationId ?? "new"; useAppStore.setState({ pendingChatMessages: {}, chatFailures: { [key]: { message: "Please help me plan tomorrow", error: "The assistant service could not finish this turn. Your saved work is unchanged.", requestId: "fixture-reference" } } }); }
