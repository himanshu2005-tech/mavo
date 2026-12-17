import { LayoutList, Map as MapIcon, Play, Plus } from "lucide-react";
import { useState } from "react";
import { workerLabel } from "../lib/crewStatus";
import { useAppStore } from "../store/app";
import type { CrewInstance } from "../types";
import { agentState, botState } from "./AgentGraph";
import { Constellation } from "./Constellation";
import { CrewAvatar } from "./CrewAvatar";
import { triggerLine } from "./CrewCard";
import { agentStyle } from "./CrewFan";
import { needsReason, nextRun } from "./CrewQuickList";
import { ago } from "./DesktopUpdateCard";
import { roomOrder, waitingCount } from "./Rooms";

type View = "list" | "map";

/** When the next agent runs: the soonest scheduled one, in words. */
function soonest(list: CrewInstance[]): string {
  const due = list.filter(c => c.is_running && c.next_run_at).sort((a, b) => Date.parse(a.next_run_at! + (a.next_run_at!.endsWith("Z") ? "" : "Z")) - Date.parse(b.next_run_at! + (b.next_run_at!.endsWith("Z") ? "" : "Z")));
  return due.length ? nextRun(due[0]).text : "—";
}

function Row({ crew, onOpen, onRun }: { crew: CrewInstance; onOpen: () => void; onRun: () => void }) {
  const state = agentState(crew);
  const draft = crew.status === "draft";
  const next = nextRun(crew);
  const waiting = waitingCount(crew) > 0 || state === "needs";
  return <li className="agent-row" data-state={state}>
    <button type="button" className="agent-row-main" onClick={onOpen} aria-label={`Open ${crew.name}`}>
      <span className="side-face lg" style={agentStyle(crew)}><CrewAvatar crew={crew} state={botState(crew)} /></span>
      <span className="agent-row-name"><b>{crew.name}</b><small>{waiting ? needsReason(crew) : crew.responsibilities}</small></span>
    </button>
    <span className="agent-cell state"><i />{draft ? "Setting up" : workerLabel(crew)}</span>
    <span className="agent-cell">{draft ? "—" : triggerLine(crew)}</span>
    <span className="agent-cell" data-tone={next.tone}>{draft ? "—" : next.text}</span>
    <span className="agent-cell muted">{crew.last_run_at ? ago(crew.last_run_at) : "Not yet"}</span>
    <span className="agent-cell end">{!draft && crew.is_running && <button type="button" className="btn-row" onClick={onRun} title={`Run ${crew.name} now`} aria-label={`Run ${crew.name} now`}><Play size={13} /></button>}</span>
  </li>;
}

/** One agent as a bento tile: its face and name, what it does, then three small facts (how it
 *  runs, when next, when last) and a quiet Run button. */
function Tile({ crew, onOpen, onRun }: { crew: CrewInstance; onOpen: () => void; onRun: () => void }) {
  const state = agentState(crew);
  const draft = crew.status === "draft";
  const next = nextRun(crew);
  const waiting = waitingCount(crew) > 0 || state === "needs";
  return <li className="bento-tile agent-tile" data-state={state}>
    <button type="button" className="agent-tile-main" onClick={onOpen} aria-label={`Open ${crew.name}`}>
      <span className="agent-tile-top">
        <span className="side-face lg" style={agentStyle(crew)}><CrewAvatar crew={crew} state={botState(crew)} /></span>
        <span className="agent-tile-state"><i />{draft ? "Setting up" : workerLabel(crew)}</span>
      </span>
      <b className="agent-tile-name">{crew.name}</b>
      <small className="agent-tile-job">{waiting ? needsReason(crew) : crew.responsibilities}</small>
    </button>
    <dl className="agent-tile-facts">
      <div><dt>Runs</dt><dd>{draft ? "—" : triggerLine(crew)}</dd></div>
      <div><dt>Next</dt><dd data-tone={next.tone}>{draft ? "—" : next.text}</dd></div>
      <div><dt>Last</dt><dd>{crew.last_run_at ? ago(crew.last_run_at) : "Not yet"}</dd></div>
    </dl>
    {!draft && crew.is_running && <button type="button" className="agent-tile-run" onClick={onRun} title={`Run ${crew.name} now`} aria-label={`Run ${crew.name} now`}><Play size={12} /></button>}
  </li>;
}

/** The numbers at the top, one small tile each. */
function Stat({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  return <div className="bento-tile bento-stat" data-tone={tone} data-text={typeof value === "string" && !/^\d/.test(value) ? true : undefined}><span>{label}</span><b>{value}</b></div>;
}

/** Your agents: a list you can scan (what each does, when it runs next, when it last ran), or the
 *  map of what they use. The list is the default. */
export function AgentsOverview({ onOpen, onRun, query }: { onOpen: (id: string) => void; onRun: (id: string) => Promise<void>; query: string }) {
  const crews = useAppStore(s => s.crew);
  const drafts = useAppStore(s => s.setupDrafts);
  const [view, setViewState] = useState<View>(() => { try { return localStorage.getItem("mavo-agents-view") === "map" ? "map" : "list"; } catch { return "list"; } });
  const setView = (next: View) => { setViewState(next); try { localStorage.setItem("mavo-agents-view", next); } catch { /* for now only */ } };
  const ordered = roomOrder(crews, drafts);
  const live = ordered.needs.length + ordered.rest.length;
  const running = [...ordered.needs, ...ordered.rest].filter(c => c.is_running).length;
  const section = (label: string, list: CrewInstance[]) => list.length > 0 && <section className="agents-section" aria-label={label}>
    <h2>{label}<span>{list.length}</span></h2>
    <ul className="bento-grid agent-tiles">{list.map(c => <Tile key={c.id} crew={c} onOpen={() => onOpen(c.id)} onRun={() => void onRun(c.id)} />)}</ul>
  </section>;
  return <div className="agents-page" data-view={view}>
    <header className="page-bar">
      <div><h1>Agents</h1><p>{live ? `${live} agent${live === 1 ? "" : "s"} · ${running} running` : "None yet"}</p></div>
      <div className="page-bar-tools">
        <div className="seg" role="tablist" aria-label="List or map">
          <button type="button" role="tab" aria-selected={view === "list"} onClick={() => setView("list")}><LayoutList size={14} />List</button>
          <button type="button" role="tab" aria-selected={view === "map"} onClick={() => setView("map")}><MapIcon size={14} />Graph</button>
        </div>
        <button type="button" className="btn-primary" onClick={() => useAppStore.getState().startAgentInChat()}><Plus size={15} />New agent</button>
      </div>
    </header>
    {view === "map" ? <div className="agents-body agents-graph"><div className="bento-tile agents-graph-tile"><Constellation crews={[...ordered.needs, ...ordered.rest, ...ordered.drafts]} onOpen={onOpen} onAsk={() => useAppStore.getState().startAgentInChat()} /></div></div> : <div className="agents-body">
      {live + ordered.drafts.length === 0 ? <div className="empty-state">
        <h2>No agents yet</h2>
        <p>An agent is a helper with one job: it reads what it needs, does the work on a schedule or when something happens, and asks you before anything that matters.</p>
        <button type="button" className="btn-primary" onClick={() => useAppStore.getState().startAgentInChat()}><Plus size={15} />Describe your first agent</button>
      </div> : <>
        <div className="bento-grid bento-stats" aria-label="At a glance">
          <Stat label="Agents" value={live} />
          <Stat label="Running" value={running} tone="good" />
          <Stat label="Need you" value={ordered.needs.length} tone={ordered.needs.length ? "warn" : undefined} />
          <Stat label="Next run" value={soonest(ordered.rest)} />
        </div>
        {section("Needs you", ordered.needs)}
        {section(ordered.needs.length || ordered.drafts.length ? "Other agents" : "Your agents", ordered.rest)}
        {section("Setting up", ordered.drafts)}
      </>}
    </div>}
  </div>;
}
