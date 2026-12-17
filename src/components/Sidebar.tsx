import { House, BookOpen, Boxes, Brain, CalendarClock, History, LayoutGrid, MessageSquare, Plus, Search, Settings, X, Zap, type LucideIcon } from "lucide-react";
import type { CrewInstance, NavId } from "../types";
import { agentState, botState } from "./AgentGraph";
import { CrewAvatar } from "./CrewAvatar";
import { agentStyle } from "./CrewFan";
import { MavoMark } from "./MavoMark";
import { roomLine, roomOrder, waitingCount } from "./Rooms";
import { StatusPill } from "./StatusPill";

/** Where the main area is: Mavo's chat, the list of agents, one agent, or a page. */
export type Place = { kind: "home" } | { kind: "chat" } | { kind: "agents" } | { kind: "agent"; id: string } | { kind: "page"; page: Exclude<NavId, "home"> };

const WORK: { page: Exclude<NavId, "home">; label: string; icon: LucideIcon }[] = [
  { page: "timeline", label: "What's next", icon: CalendarClock },
  { page: "activity", label: "What happened", icon: History },
];
const SETUP: { page: Exclude<NavId, "home">; label: string; icon: LucideIcon }[] = [
  { page: "resources", label: "Connections", icon: Boxes },
  { page: "actions", label: "Action rules", icon: Zap },
  { page: "library", label: "Library", icon: BookOpen },
  { page: "knowledge", label: "Knowledge", icon: Brain },
];

function Item({ icon: Icon, label, current, onClick, count }: { icon: LucideIcon; label: string; current: boolean; onClick: () => void; count?: number }) {
  return <button type="button" className="side-link" aria-current={current ? "page" : undefined} onClick={onClick} title={label}>
    <Icon size={16} strokeWidth={1.75} aria-hidden="true" /><span className="side-label">{label}</span>
    {!!count && <i className="side-count" aria-label={`${count} need you`}>{count}</i>}
  </button>;
}

function AgentRow({ crew, current, onPick }: { crew: CrewInstance; current: boolean; onPick: () => void }) {
  const count = waitingCount(crew);
  const line = roomLine(crew);
  return <button type="button" className="side-agent" aria-current={current ? "page" : undefined} data-state={agentState(crew)} onClick={onPick} aria-label={`${crew.name}: ${line}`} title={`${crew.name}: ${line}`}>
    <span className="side-face" style={agentStyle(crew)}><CrewAvatar crew={crew} state={botState(crew)} /></span>
    <span className="side-agent-text"><b>{crew.name}</b><small>{line}</small></span>
    {count > 0 ? <i className="side-count" aria-label={`${count} waiting for you`}>{count}</i> : <span className="side-dot" aria-hidden="true" />}
  </button>;
}

/** The one column on the left: Mavo, a new chat, the places, and your agents by what they need. */
export function Sidebar({ place, onGo, crews, drafts, query, onQuery }: { place: Place; onGo: (place: Place) => void; crews: CrewInstance[]; drafts: CrewInstance[]; query: string; onQuery: (q: string) => void }) {
  const q = query.trim().toLowerCase();
  const found = (c: CrewInstance) => !q || `${c.name} ${c.responsibilities}`.toLowerCase().includes(q);
  const ordered = roomOrder(crews, drafts);
  const needs = ordered.needs.filter(found), rest = ordered.rest.filter(found), setting = ordered.drafts.filter(found);
  const waiting = ordered.needs.length;
  const isPage = (page: NavId) => place.kind === "page" && place.page === page;
  const isAgent = (id: string) => place.kind === "agent" && place.id === id;
  const group = (label: string, list: CrewInstance[]) => list.length > 0 && <div className="side-group" role="group" aria-label={label}>
    <p className="side-heading">{label}</p>
    {list.map(c => <AgentRow key={c.id} crew={c} current={isAgent(c.id)} onPick={() => onGo({ kind: "agent", id: c.id })} />)}
  </div>;
  return <nav className="sidebar rail" aria-label="Mavo" data-collapsed>
    <div className="side-top">
      <span className="side-brand"><MavoMark size={21} label="Mavo" /></span>
    </div>
    <button type="button" className="side-new" onClick={() => onGo({ kind: "chat" })} title="New agent or question"><Plus size={16} aria-hidden="true" /><span className="side-label">Ask Mavo</span><kbd className="side-label">Ctrl K</kbd></button>
    <div className="side-scroll">
      <div className="side-group">
        <Item icon={House} label="Home" current={place.kind === "home"} onClick={() => onGo({ kind: "home" })} />
        <Item icon={MessageSquare} label="Chat" current={place.kind === "chat"} onClick={() => onGo({ kind: "chat" })} />
        <Item icon={LayoutGrid} label="Agents" current={place.kind === "agents"} count={waiting} onClick={() => onGo({ kind: "agents" })} />
        {WORK.map(w => <Item key={w.page} icon={w.icon} label={w.label} current={isPage(w.page)} onClick={() => onGo({ kind: "page", page: w.page })} />)}
      </div>
      <div className="side-group">
        <p className="side-heading">Set up</p>
        {SETUP.map(w => <Item key={w.page} icon={w.icon} label={w.label} current={isPage(w.page)} onClick={() => onGo({ kind: "page", page: w.page })} />)}
      </div>
      {(crews.length > 0 || drafts.length > 0) && <div className="side-find">
        <Search size={13} aria-hidden="true" />
        <input aria-label="Find an agent" placeholder="Find an agent" value={query} onChange={e => onQuery(e.target.value)} />
        {query && <button type="button" aria-label="Clear search" onClick={() => onQuery("")}><X size={12} /></button>}
      </div>}
      {group("Needs you", needs)}
      {group(needs.length || setting.length ? "Your agents" : "Agents", rest)}
      {group("Setting up", setting)}
      {q && !needs.length && !rest.length && !setting.length && <p className="side-empty">No agent matches.</p>}
    </div>
    <div className="side-foot">
      <Item icon={Settings} label="Settings" current={isPage("settings")} onClick={() => onGo({ kind: "page", page: "settings" })} />
      <StatusPill />
    </div>
  </nav>;
}
