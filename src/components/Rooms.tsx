import { EmptyNote } from "./EmptyNote";
import { Map as MapIcon, PanelLeftClose, PanelLeftOpen, Plus, Sparkles } from "lucide-react";
import { forwardRef, useEffect, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useIsPresent } from "motion/react";
import { ChatPage } from "../pages/ChatPage";
import { OPEN_CREW, takeOpenCrew } from "../lib/openCrew";
import { useAppStore } from "../store/app";
import type { CrewInstance } from "../types";
import { agentState, botState } from "./AgentGraph";
import { CrewAvatar } from "./CrewAvatar";
import { AgentRoom } from "./AgentRoom";
import { agentStyle } from "./CrewFan";
import { CrewDetail } from "./CrewDetail";
import { ErrorBoundary } from "./ErrorBoundary";
import { AgentPanel } from "./GraphPanels";

// One feel for every move: quick, soft, no bounce to wait on.
const MAVO = "mavo";

// The next room mounts immediately. A fading-out room must never accept input.
const RoomTransition = forwardRef<HTMLDivElement, { children: ReactNode }>(function RoomTransition({ children }, ref) {
  const present = useIsPresent();
  return <motion.div ref={ref} className="room-swap" inert={present ? undefined : true} aria-hidden={present ? undefined : true} initial={{ opacity: .65, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>{children}</motion.div>;
});

/** How many things wait for the person in this agent's room. */
export function waitingCount(crew: CrewInstance): number {
  return (crew.asks?.length ?? 0) + (crew.question ? 1 : 0) + (crew.held ? 1 : 0) + (crew.limit ? 1 : 0);
}

/** The one line under an agent's name: what needs you, what it is doing, or what it last found. */
/** Its status on the left bar, in one word: never its report, a time or "waiting for a
 *  result". What it asks and what it found are in its room, opened when the person clicks. */
export function roomLine(crew: CrewInstance): string {
  if (crew.status === "draft") return "Setting up";
  if (crew.asks?.length || agentState(crew) === "needs") return "Needs you";
  if (agentState(crew) === "working") return "Working";
  return crew.is_running ? "Ready" : "Stopped";
}

/** The agents, in the order they matter: those that need you, then the rest, then
 *  drafts being set up. */
export function roomOrder(crews: CrewInstance[], drafts: CrewInstance[]) {
  const live = crews.filter(c => c.status !== "draft");
  const needs = live.filter(c => waitingCount(c) > 0 || agentState(c) === "needs");
  const rest = live.filter(c => !needs.includes(c));
  return { needs, rest, drafts: [...drafts, ...crews.filter(c => c.status === "draft" && !drafts.some(d => d.id === c.id))] };
}

function RoomRow({ crew, active, onPick, number }: { crew: CrewInstance; active: boolean; onPick: () => void; number?: number }) {
  const count = waitingCount(crew);
  return <motion.button layout="position" className="room-row" aria-label={`${crew.name}: ${roomLine(crew)}`} title={`${crew.name}: ${roomLine(crew)}`} aria-current={active || undefined} data-state={agentState(crew)} onClick={onPick}>
    {active && <motion.span layoutId="room-active" className="room-active" />}
    <span className="map-face sm has-bot" style={agentStyle(crew)}><CrewAvatar crew={crew} state={botState(crew)} /></span>
    <span className="room-row-text"><b>{crew.name}</b><span>{roomLine(crew)}</span></span>
    {number !== undefined && count === 0 && <span className="room-number" aria-hidden="true">{String(number).padStart(2, "0")}</span>}
    <AnimatePresence>{count > 0 && <motion.i key="count" className="room-count" aria-label={`${count} waiting for you`}
      initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ opacity: 0 }}>{count}</motion.i>}</AnimatePresence>
  </motion.button>;
}

/** Mavo as rooms: agents only on the left, and the room you pick on
 *  the right. The map is one press away, as the overview. */
export function Rooms({ onOverview, query = "", crews: given, drafts: givenDrafts, coreChatRequest = 0 }: { onOverview: () => void; query?: string; crews?: CrewInstance[]; drafts?: CrewInstance[]; coreChatRequest?: number }) {
  const stored = useAppStore(s => s.crew);
  const storedDrafts = useAppStore(s => s.setupDrafts);
  const [collapsed, setCollapsed] = useState(false);
  const crews = given ?? stored, drafts = givenDrafts ?? storedDrafts;
  const focusAgent = useAppStore(s => s.focusAgent);
  // Mavo opens on its chat; an agent's page opens only when the person opens it (a click, a
  // card's Open, an alert's Open), never from where they were last time.
  const [room, setRoom] = useState<string>(MAVO);
  const [settings, setSettings] = useState(false);
  const pick = (id: string) => { setRoom(id); setSettings(false); };
  // Core chat is reached from the top Chat tab, not an extra sidebar room.
  // Run before focusAgent so an explicit agent deep link still takes precedence.
  useEffect(() => { if (coreChatRequest) pick(MAVO); }, [coreChatRequest]);
  // Update crew (an agent's Instructions): Mavo Core's chat, on that agent.
  const refineRequest = useAppStore(s => s.refineRequest);
  useEffect(() => { if (refineRequest) pick(MAVO); }, [refineRequest]);
  // Opened from elsewhere (a card in chat, a desktop alert's Open): that agent's room.
  useEffect(() => { if (focusAgent) { pick(focusAgent); useAppStore.getState().openAgent(null); } }, [focusAgent]);
  useEffect(() => {
    const take = () => { const id = takeOpenCrew(); if (id) pick(id); };
    const onStorage = (e: StorageEvent) => { if (e.key === OPEN_CREW && e.newValue) take(); };
    take();
    window.addEventListener("storage", onStorage); window.addEventListener("focus", take);
    return () => { window.removeEventListener("storage", onStorage); window.removeEventListener("focus", take); };
  }, []);

  // The bar's search narrows the list (by name or job).
  const q = query.trim().toLowerCase();
  const found = (c: CrewInstance) => !q || `${c.name} ${c.responsibilities}`.toLowerCase().includes(q);
  const ordered = roomOrder(crews, drafts);
  const needs = ordered.needs.filter(found), rest = ordered.rest.filter(found), setting = ordered.drafts.filter(found);
  const all = [...ordered.needs, ...ordered.rest, ...ordered.drafts];
  const crew = all.find(c => c.id === room);
  const shown = room === MAVO || !crew ? MAVO : room;
  return <div className="rooms" data-sidebar-collapsed={collapsed}>
    <nav className="rooms-rail" aria-label="Rooms">
      <div className="rooms-heading"><span>Agents</span><button type="button" className="rooms-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed} aria-controls="workspace-room-list" title={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed(value => !value)}>{collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}</button></div>
      <button className="room-new" title="New agent" aria-label="New agent" onClick={() => { pick(MAVO); useAppStore.getState().startInChat("Make an agent that "); }}><Plus size={16} /><span>New agent</span></button>
      <div className="rooms-list" id="workspace-room-list">
      {needs.length > 0 && <><p className="rooms-label">Needs you</p>{needs.map(c => <RoomRow key={c.id} crew={c} number={all.indexOf(c) + 1} active={shown === c.id} onPick={() => pick(c.id)} />)}</>}
      {rest.length > 0 && <>{(needs.length > 0 || setting.length > 0) && <p className="rooms-label">Agents</p>}{rest.map(c => <RoomRow key={c.id} crew={c} number={all.indexOf(c) + 1} active={shown === c.id} onPick={() => pick(c.id)} />)}</>}
      {setting.length > 0 && <><p className="rooms-label">Setting up</p>{setting.map(c => <RoomRow key={c.id} crew={c} number={all.indexOf(c) + 1} active={shown === c.id} onPick={() => pick(c.id)} />)}</>}
      {q && !needs.length && !rest.length && !setting.length && <p className="rooms-empty">No agent matches.</p>}
      {!q && !all.length && <EmptyNote className="rooms-first" word="Zip. Nada." info="Agents are helpers that work for you in the background. Each has one job: it reads what it needs (mail, calendar, the web), plans, and acts, asking you before anything that matters. Make one by telling Mavo what you need." />}
      </div>
      <button className="room-overview" title="Map" onClick={onOverview}><MapIcon size={16} /><span>Map</span><span className="room-overview-note">Your agents, connected</span></button>
    </nav>
    <main className="rooms-main">
      <AnimatePresence mode="popLayout" initial={false}>
        <RoomTransition key={shown}>
          <ErrorBoundary key={shown}>
            {shown === MAVO ? <div className="room-mavo-chat"><ChatPage docked /></div>
              : crew!.status === "draft" ? <section className="room room-draft"><header className="room-head"><Sparkles size={16} /><h2>{crew!.name}</h2></header><div className="room-feed"><CrewDetail crew={crew!} /></div></section>
              : <AgentRoom crew={crew!} onSettings={() => setSettings(open => !open)} />}
          </ErrorBoundary>
        </RoomTransition>
      </AnimatePresence>
      <AnimatePresence>
        {settings && crew && crew.status !== "draft" && <motion.aside key="drawer" className="room-drawer" aria-label={`${crew.name} settings`}
          initial={{ x: 8, opacity: .65 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 8, opacity: 0 }}>
          <ErrorBoundary key={crew.id}><AgentPanel crew={crew} settingsOnly onClose={() => setSettings(false)} /></ErrorBoundary>
        </motion.aside>}
      </AnimatePresence>
    </main>
  </div>;
}
