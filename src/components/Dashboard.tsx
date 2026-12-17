import { ArrowRight, ArrowUp, CalendarClock, CircleAlert, History, LayoutGrid, Plug, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { api } from "../lib/api";
import { parseTime } from "../lib/time";
import { LIBRARY } from "../lib/library";
import { agentWords, oneLine } from "../lib/oneLine";
import { happenings, type Happening } from "../pages/EmptyPages";
import { useAppStore } from "../store/app";
import type { Timeline } from "../types";
import { agentState } from "./AgentGraph";
import { Constellation } from "./Constellation";
import { waitingCount } from "./Rooms";

type Go = (to: { kind: "chat" } | { kind: "agents" } | { kind: "agent"; id: string } | { kind: "page"; page: "timeline" | "activity" | "resources" | "library" }) => void;

const time = (iso: string) => parseTime(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const day = (iso: string) => {
  const d = parseTime(iso), now = new Date();
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1);
  if (d.toDateString() === now.toDateString()) return "Today";
  if (d.toDateString() === tomorrow.toDateString()) return "Tomorrow";
  return d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
};
function greeting() { const h = new Date().getHours(); return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; }

/** One tile: a small label with an icon, an optional link to the full page, and its content. */
function Tile({ area, label, icon, more, children, tone }: { area: string; label: string; icon: ReactNode; more?: () => void; children: ReactNode; tone?: string }) {
  return <section className="dash-tile" style={{ gridArea: area }} data-tone={tone} aria-label={label}>
    <header className="dash-tile-head"><span className="dash-tile-label">{icon}{label}</span>
      {more && <button type="button" className="dash-more" onClick={more} aria-label={`Open ${label}`}><ArrowRight size={14} /></button>}</header>
    {children}
  </section>;
}

/** Mavo's home: what to ask, what's next, your agents, today, and what needs you, as tiles. */
export function Dashboard({ onGo }: { onGo: Go }) {
  const crew = useAppStore(s => s.crew);
  const epoch = useAppStore(s => s.workspaceEpoch);
  const [text, setText] = useState("");
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [list, setList] = useState<Happening[] | null>(null);
  const [connected, setConnected] = useState<{ name: string; on: boolean }[] | null>(null);

  useEffect(() => {
    let live = true;
    void api.timeline(7).then(t => { if (live) setTimeline(t); }).catch(() => { if (live) setTimeline(null); });
    void Promise.all([api.actions(), api.crewRuns(), api.reminderHistory()]).then(([a, r, m]) => { if (live) setList(happenings(a, r, m)); }).catch(() => { if (live) setList([]); });
    void Promise.allSettled([api.connectors(), api.resourceAccess()]).then(([apps, res]) => {
      if (!live) return;
      const short = (name: string) => name === "Public feeds" ? "News" : name.replace(/ Workspace$/, "");
      setConnected([
        ...(apps.status === "fulfilled" ? apps.value.filter(p => p.configured).map(p => ({ name: short(p.name), on: !!p.connected })) : []),
        { name: "Weather", on: res.status === "fulfilled" && !!res.value.weather },
        { name: "Location", on: res.status === "fulfilled" && !!res.value.location },
      ].slice(0, 8));
    });
    return () => { live = false; };
  }, [epoch]);

  const today = useMemo(() => (list ?? []).filter(h => parseTime(h.at).toDateString() === new Date().toDateString()), [list]);
  const done = today.filter(h => h.outcome === "done").length, failed = today.filter(h => h.outcome === "failed").length;
  const needs = crew.filter(c => waitingCount(c) > 0);
  const running = crew.filter(c => ["running", "working"].includes(agentState(c))).length;
  const upcoming = (timeline?.upcoming ?? []).slice(0, 4);
  const latest = (list ?? []).filter(h => h.outcome !== "waiting").slice(0, 5);
  const ideas = useMemo(() => LIBRARY.slice(0, 3), []);

  async function ask(e: FormEvent) {
    e.preventDefault();
    const words = text.trim(); if (!words) return;
    setText("");
    try {
      const chat = await api.createCoreConversation();
      const store = useAppStore.getState();
      store.upsertConversation(chat); store.setActiveConversation(chat.id); store.setPage("chat");
      const { sendCoreMessage } = await import("../lib/chatController");
      await sendCoreMessage(chat, words);
    } catch { useAppStore.getState().startInChat(words); }
  }

  return <div className="dash" aria-label="Home">
    <header className="dash-hello">
      <p>{new Date().toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</p>
      <h1>{greeting()}</h1>
    </header>
    <div className="dash-grid">
      <section className="dash-tile dash-ask" style={{ gridArea: "ask" }} aria-label="Ask Mavo">
        <span className="dash-tile-label"><Sparkles size={14} />Ask Mavo</span>
        <h2>What should Mavo do?</h2>
        <form onSubmit={e => void ask(e)} className="dash-ask-box">
          <input aria-label="Ask Mavo" placeholder="Check my mail every morning and tell me what needs a reply…" value={text} onChange={e => setText(e.target.value)} />
          <button type="submit" aria-label="Send" disabled={!text.trim()}><ArrowUp size={16} /></button>
        </form>
        <div className="dash-chips">{["What's on my calendar tomorrow?", "Clear my temp files every day", "Which emails need a reply?"].map(s =>
          <button key={s} type="button" onClick={() => setText(s)}>{s}</button>)}</div>
      </section>

      <Tile area="next" label="Next up" icon={<CalendarClock size={14} />} more={() => onGo({ kind: "page", page: "timeline" })}>
        {upcoming.length ? <ol className="dash-next">{upcoming.map((e, i) => <li key={i}>
          <time><b>{time(e.at)}</b><small>{day(e.at)}</small></time>
          <span><b>{oneLine(e.title)}</b><small>{agentWords(e.crew_name)}</small></span>
        </li>)}</ol> : <p className="dash-empty">{timeline ? "Nothing planned this week." : "Loading…"}</p>}
      </Tile>

      <Tile area="crew" label="Your crew" icon={<LayoutGrid size={14} />} more={() => onGo({ kind: "agents" })}>
        <p className="dash-crew-line"><b>{crew.length}</b> {crew.length === 1 ? "agent" : "agents"} · <b>{running}</b> running · drag one to move it</p>
        <div className="dash-crew"><Constellation crews={crew} compact onOpen={id => onGo({ kind: "agent", id })} onAsk={() => onGo({ kind: "chat" })} /></div>
      </Tile>

      <Tile area="today" label="Today" icon={<History size={14} />} more={() => onGo({ kind: "page", page: "activity" })}>
        <p className="dash-big">{list ? today.length : "–"}<small>things done by your agents</small></p>
        <div className="dash-split">
          <span data-tone="good"><b>{done}</b>worked</span>
          <span data-tone={failed ? "bad" : undefined}><b>{failed}</b>didn't work</span>
        </div>
        {today.length > 0 && <div className="dash-bar" aria-hidden="true"><i style={{ flex: done || 0.0001 }} data-tone="good" /><i style={{ flex: failed }} data-tone="bad" /><i style={{ flex: Math.max(0, today.length - done - failed) }} /></div>}
      </Tile>

      <Tile area="needs" label="Needs you" icon={<CircleAlert size={14} />} tone={needs.length ? "warn" : undefined} more={needs.length ? () => onGo({ kind: "agent", id: needs[0].id }) : undefined}>
        <p className="dash-big">{needs.length}<small>{needs.length ? "waiting for your answer" : "All clear"}</small></p>
        {needs.slice(0, 2).map(c => <button key={c.id} type="button" className="dash-need" onClick={() => onGo({ kind: "agent", id: c.id })}>{c.name}<ArrowRight size={13} /></button>)}
      </Tile>

      <Tile area="latest" label="Latest" icon={<History size={14} />} more={() => onGo({ kind: "page", page: "activity" })}>
        {latest.length ? <ul className="dash-latest">{latest.map(h => <li key={h.id} data-outcome={h.outcome}>
          <i aria-hidden="true" /><span title={h.target ? `${h.what} · ${oneLine(h.target)}` : h.what}><b>{h.what}</b>{h.target && <small>{oneLine(h.target)}</small>}</span>
          <em>{agentWords(h.agent)}</em><time>{time(h.at)}</time>
        </li>)}</ul> : <p className="dash-empty">{list ? "Nothing yet." : "Loading…"}</p>}
      </Tile>

      <Tile area="links" label="Connected" icon={<Plug size={14} />} more={() => onGo({ kind: "page", page: "resources" })}>
        <ul className="dash-links">{(connected ?? []).map(c => <li key={c.name} data-on={c.on || undefined}><i aria-hidden="true" />{c.name}<small>{c.on ? "On" : "Off"}</small></li>)}</ul>
      </Tile>

      <Tile area="ideas" label="Try one" icon={<Sparkles size={14} />} more={() => onGo({ kind: "page", page: "library" })}>
        <ul className="dash-ideas">{ideas.map(a => <li key={a.name}><button type="button" onClick={() => useAppStore.getState().startInChat(a.prompt)}><b>{a.name}</b><small>{a.goal}</small></button></li>)}</ul>
      </Tile>
    </div>
  </div>;
}
