import { Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { AgentPanel } from "../components/GraphPanels";
import { AgentRoom } from "../components/AgentRoom";
import { AgentsOverview } from "../components/AgentsOverview";
import { CrewDetail } from "../components/CrewDetail";
import { Dashboard } from "../components/Dashboard";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { PageHeader } from "../components/PageHeader";
import { Sidebar, type Place } from "../components/Sidebar";
import { api } from "../lib/api";
import { OPEN_CREW, takeOpenCrew } from "../lib/openCrew";
import { watchRun } from "../lib/runOutcome";
import { useAppStore } from "../store/app";
import type { NavId } from "../types";
import { ActionsPage } from "./ActionsPage";
import { ChatPage } from "./ChatPage";
import { ActivityView } from "./EmptyPages";
import { KnowledgePage } from "./KnowledgePage";
import { LibraryPage } from "./LibraryPage";
import { ResourcesPage } from "./ResourcesPage";
import { SettingsPage } from "./SettingsPage";
import { TimelineView } from "./TimelinePage";

function Page({ page }: { page: Exclude<NavId, "home"> }) {
  switch (page) {
    case "library": return <LibraryPage />;
    case "knowledge": return <KnowledgePage />;
    case "settings": return <SettingsPage />;
    case "resources": return <ResourcesPage />;
    case "actions": return <ActionsPage />;
    case "timeline": return <><PageHeader eyebrow="Agents" title="What's next" description="What your agents will do, in order." /><div className="page-content"><div className="narrow"><TimelineView /></div></div></>;
    case "activity": return <><PageHeader eyebrow="Agents" title="What happened" description="What your agents have done." /><div className="page-content"><div className="narrow"><ActivityView /></div></div></>;
  }
}

/** Mavo's window: one column on the left (the places, and your agents), and the place you are
 *  in beside it. Mavo opens on its chat. */
export function Home() {
  const { crew, setupDrafts, page, focusAgent, chatFocus, refineRequest, statusError, executionError } = useAppStore(useShallow(s => ({ crew: s.crew, setupDrafts: s.setupDrafts, page: s.page, focusAgent: s.focusAgent, chatFocus: s.chatFocus, refineRequest: s.refineRequest, statusError: s.statusError, executionError: s.executionError })));
  const [place, setPlace] = useState<Place>({ kind: "home" });
  const [query, setQuery] = useState("");
  const [settings, setSettings] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [runNote, setRunNote] = useState<string | null>(null);

  const go = (next: Place) => {
    setPlace(next); setSettings(false);
    useAppStore.getState().setPage(next.kind === "page" ? next.page : "home");
  };
  // Another part of Mavo asked for a page (an alert's "Set up Telegram"), the chat (start an
  // agent, change one), or one agent (a card in chat, a desktop alert's Open).
  useEffect(() => { if (page !== "home") setPlace({ kind: "page", page }); }, [page]);
  useEffect(() => { if (chatFocus) setPlace({ kind: "chat" }); }, [chatFocus]);
  useEffect(() => { if (refineRequest) setPlace({ kind: "chat" }); }, [refineRequest]);
  useEffect(() => { if (focusAgent) { setPlace({ kind: "agent", id: focusAgent }); useAppStore.getState().openAgent(null); } }, [focusAgent]);
  useEffect(() => {
    const take = () => { const id = takeOpenCrew(); if (id) setPlace({ kind: "agent", id }); };
    const onStorage = (e: StorageEvent) => { if (e.key === OPEN_CREW && e.newValue) take(); };
    take();
    window.addEventListener("storage", onStorage); window.addEventListener("focus", take);
    return () => { window.removeEventListener("storage", onStorage); window.removeEventListener("focus", take); };
  }, []);
  // Ctrl+K: straight to the box to ask Mavo.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); useAppStore.getState().setPage("chat"); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // "Run now": it then says how the run ended, so it never looks like nothing happened.
  const runNow = async (id: string) => {
    const agent = crew.find(c => c.id === id);
    try { useAppStore.getState().upsertCrew(await api.checkCrew(id)); setRunError(null); }
    catch (reason) { setRunError(reason instanceof Error ? reason.message : "Could not run it."); window.setTimeout(() => setRunError(null), 6000); return; }
    void watchRun(id, agent?.name ?? "The agent", agent?.trigger_type, setRunNote);
  };

  const all = [...crew, ...setupDrafts.filter(d => !crew.some(c => c.id === d.id))];
  const agent = place.kind === "agent" ? all.find(c => c.id === place.id) : undefined;
  // An agent that was deleted while open: back to the list.
  useEffect(() => { if (place.kind === "agent" && !agent && crew.length + setupDrafts.length > 0) setPlace({ kind: "agents" }); }, [place, agent, crew.length, setupDrafts.length]);
  const problem = statusError || runError || executionError;

  return <div className="shell">
    <Sidebar place={place} onGo={go} crews={crew} drafts={setupDrafts} query={query} onQuery={setQuery} />
    <main className="shell-main" data-place={place.kind}>
      {problem && <p role="alert" className="shell-alert">{problem}</p>}
      {runNote && !problem && <p role="status" className="shell-alert shell-note">{runNote}</p>}
      <ErrorBoundary key={place.kind === "agent" ? place.id : place.kind === "page" ? place.page : place.kind}>
        {place.kind === "home" ? <div className="main-page"><Dashboard onGo={go} /></div>
          : place.kind === "chat" ? <div className="main-chat"><ChatPage docked /></div>
          : place.kind === "agents" ? <AgentsOverview query={query} onRun={runNow} onOpen={id => go({ kind: "agent", id })} />
          : place.kind === "page" ? <div className="main-page workspace-body"><Page page={place.page} /></div>
          : agent?.status === "draft" ? <section className="room room-draft"><header className="room-head"><Sparkles size={16} /><h2>{agent.name}</h2></header><div className="room-feed"><CrewDetail crew={agent} /></div></section>
          : agent ? <div className="main-room"><AgentRoom crew={agent} onSettings={() => setSettings(open => !open)} />
              {settings && <aside className="room-drawer" aria-label={`${agent.name} settings`}><ErrorBoundary key={agent.id}><AgentPanel crew={agent} settingsOnly onClose={() => setSettings(false)} /></ErrorBoundary></aside>}</div>
          : null}
      </ErrorBoundary>
    </main>
  </div>;
}
