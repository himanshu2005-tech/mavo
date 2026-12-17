import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { appIcon } from "../lib/appIcon";
import type { CrewInstance } from "../types";
import { agentState, botState } from "./AgentGraph";
import { CrewAvatar } from "./CrewAvatar";
import { agentStyle } from "./CrewFan";
import { MavoMark } from "./MavoMark";
import { roomLine, waitingCount } from "./Rooms";

/** The apps an agent works with, from what it may read and do: "google:gmail:read" is Gmail,
 *  "action:windows.clean_temp" is this PC. Alerts and the model are Mavo's own, not apps. */
const APP_NAMES: Record<string, string> = {
  gmail: "Gmail", calendar: "Calendar", tasks: "Tasks", contacts: "Contacts", drive: "Drive", youtube: "YouTube",
  notion: "Notion", slack: "Slack", whatsapp: "WhatsApp", github: "GitHub", browser: "Web", web: "Web",
  files: "Files", notes: "Notes", terminal: "Terminal", project: "Projects", windows: "This PC", device: "This PC",
  weather: "Weather", feeds: "News", news: "News", location: "Location",
};
export function appsOf(crew: Pick<CrewInstance, "permissions">): { key: string; name: string }[] {
  const seen = new Map<string, string>();
  for (const code of crew.permissions ?? []) {
    const parts = code.replace(/^action:/, "").replace(/^google[:.]/, "").split(/[:.]/);
    const key = parts[0] === "device" ? "windows" : parts[0];
    const name = APP_NAMES[key];
    if (name && ![...seen.values()].includes(name)) seen.set(key, name);
  }
  return [...seen].map(([key, name]) => ({ key, name })).slice(0, 6);
}

type Point = { x: number; y: number };
const SAVED = "mavo-constellation";
function saved(): Record<string, Point> { try { return JSON.parse(localStorage.getItem(SAVED) ?? "{}"); } catch { return {}; } }

/** Where each agent sits: on an oval around Mavo, evenly, the first at the top right. */
function ring(n: number, i: number): Point {
  if (n === 1) return { x: 76, y: 50 };
  const a = -Math.PI / 2 + Math.PI / Math.max(n, 3) + (2 * Math.PI * i) / n;
  return { x: 50 + 34 * Math.cos(a), y: 50 + 36 * Math.sin(a) };
}

/** A soft curve from one point to another, bowed a little to one side. */
function curve(a: Point, b: Point, bow = 0.12): string {
  const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
  const dx = b.x - a.x, dy = b.y - a.y;
  return `M ${a.x} ${a.y} Q ${mx - dy * bow} ${my + dx * bow} ${b.x} ${b.y}`;
}

/** Mavo at the centre and every agent around it, each joined to Mavo by a line that flows while
 *  the agent works. Each agent's apps hang off it as small dots. Drag an agent to move it (it
 *  stays there); point at one to see what it is doing; click to open it. */
export function Constellation({ crews, onOpen, onAsk, compact = false }: { crews: CrewInstance[]; onOpen: (id: string) => void; onAsk?: () => void; compact?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [moved, setMoved] = useState<Record<string, Point>>(saved);
  const drag = useRef<{ id: string; start: Point; from: Point; moved: boolean } | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => { try { localStorage.setItem(SAVED, JSON.stringify(moved)); } catch { /* only for now */ } }, [moved]);

  const nodes = useMemo(() => crews.map((c, i) => ({ crew: c, at: moved[c.id] ?? ring(crews.length, i), state: agentState(c), apps: appsOf(c) })), [crews, moved]);
  const core = { x: 50, y: 50 };

  function down(e: ReactPointerEvent, id: string, at: Point) {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { id, start: { x: e.clientX, y: e.clientY }, from: at, moved: false };
  }
  function move(e: ReactPointerEvent) {
    const d = drag.current, el = box.current; if (!d || !el) return;
    const dx = e.clientX - d.start.x, dy = e.clientY - d.start.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true;
    const r = el.getBoundingClientRect();
    const x = Math.min(94, Math.max(6, d.from.x + (dx / r.width) * 100)), y = Math.min(90, Math.max(10, d.from.y + (dy / r.height) * 100));
    setMoved(m => ({ ...m, [d.id]: { x, y } }));
  }
  function up(id: string) {
    const d = drag.current; drag.current = null;
    if (d && !d.moved) onOpen(id);
  }

  const working = nodes.some(n => n.state === "working" || n.state === "running");
  return <div className="constellation" ref={box} data-compact={compact || undefined} data-live={working || undefined} onPointerMove={move}>
    <svg className="cn-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <ellipse className="cn-orbit" cx="50" cy="50" rx="34" ry="36" />
      <ellipse className="cn-orbit cn-orbit-in" cx="50" cy="50" rx="18" ry="20" />
      {nodes.map(n => {
        const lit = hover === n.crew.id;
        return <g key={n.crew.id} data-state={n.state} data-lit={lit || undefined}>
          <path className="cn-link" d={curve(core, n.at)} />
          {(n.state === "working" || n.state === "running") && <path className="cn-flow" d={curve(core, n.at)} />}
          {n.apps.map((a, j) => { const p = satellite(n.at, j, n.apps.length); return <path key={a.key} className="cn-app-link" d={`M ${n.at.x} ${n.at.y} L ${p.x} ${p.y}`} />; })}
        </g>;
      })}
    </svg>

    <button type="button" className="cn-core" style={{ left: "50%", top: "50%" }} onClick={onAsk} aria-label="Mavo: ask for a new agent" title="Ask Mavo">
      <span className="cn-core-ring" aria-hidden="true" /><span className="cn-core-ring cn-core-ring-2" aria-hidden="true" />
      <MavoMark size={16} /><small>{crews.length} {crews.length === 1 ? "agent" : "agents"}</small>
    </button>

    {nodes.map(n => <div key={n.crew.id}>
      {n.apps.map((a, j) => { const p = satellite(n.at, j, n.apps.length); const Icon = appIcon(a.key); return <span key={a.key} className="cn-app" style={{ left: `${p.x}%`, top: `${p.y}%` }} title={a.name} data-lit={hover === n.crew.id || undefined}><Icon size={11} /><em>{a.name}</em></span>; })}
      <button type="button" className="cn-agent" data-state={n.state} data-lit={hover === n.crew.id || undefined}
        data-card-up={n.at.y > 50 || undefined} data-card-side={n.at.x < 28 ? "left" : n.at.x > 72 ? "right" : undefined}
        style={{ left: `${n.at.x}%`, top: `${n.at.y}%`, ...agentStyle(n.crew) } as CSSProperties}
        onPointerDown={e => down(e, n.crew.id, n.at)} onPointerUp={() => up(n.crew.id)}
        onMouseEnter={() => setHover(n.crew.id)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(n.crew.id)} onBlur={() => setHover(null)}
        onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(n.crew.id); } }}
        aria-label={`${n.crew.name}: ${roomLine(n.crew)}`}>
        <span className="cn-face"><CrewAvatar crew={n.crew} state={botState(n.crew)} /></span>
        {waitingCount(n.crew) > 0 && <i className="cn-count">{waitingCount(n.crew)}</i>}
        <span className="cn-name">{n.crew.name}</span>
        <span className="cn-card" role="tooltip"><b>{n.crew.name}</b><small>{roomLine(n.crew)}</small>{n.apps.length > 0 && <small className="cn-card-apps">{n.apps.map(a => a.name).join(" · ")}</small>}<em>Click to open · drag to move</em></span>
      </button>
    </div>)}

    {!crews.length && <p className="cn-empty">No agents yet. Press Mavo to ask for your first one.</p>}
    {Object.keys(moved).length > 0 && !compact && <button type="button" className="cn-reset" onClick={() => setMoved({})}>Tidy up</button>}
  </div>;
}

/** An app's dot: a little further out from Mavo than its agent, fanned around that direction. */
function satellite(at: Point, j: number, n: number): Point {
  const out = Math.atan2(at.y - 50, at.x - 50 || 0.001);
  const spread = Math.min(1.9, 0.55 * (n - 1));
  const a = out + (n === 1 ? 0 : -spread / 2 + (spread * j) / (n - 1));
  return { x: at.x + 9 * Math.cos(a), y: at.y + 11 * Math.sin(a) };
}

/** One agent's own map, for its page: Mavo, then the agent, then every app it works with. Lines
 *  flow while it runs. */
export function AgentOrbit({ crew }: { crew: CrewInstance }) {
  const apps = appsOf(crew);
  const state = agentState(crew);
  const live = state === "working" || state === "running";
  const me = { x: 46, y: 50 }, mavo = { x: 10, y: 50 };
  const appAt = (i: number) => ({ x: 84, y: apps.length === 1 ? 50 : 14 + (72 * i) / (apps.length - 1) });
  return <div className="orbit" data-state={state} aria-label={`${crew.name} and what it works with`}>
    <svg className="cn-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <path className="cn-link" d={curve(mavo, me, 0)} />{live && <path className="cn-flow" d={curve(mavo, me, 0)} />}
      {apps.map((a, i) => <g key={a.key}><path className="cn-link" d={curve(me, appAt(i), 0.08)} />{live && <path className="cn-flow" d={curve(me, appAt(i), 0.08)} />}</g>)}
    </svg>
    <span className="orbit-mavo" style={{ left: `${mavo.x}%`, top: `${mavo.y}%` }}><MavoMark size={12} /></span>
    <span className="orbit-me" data-state={state} style={{ left: `${me.x}%`, top: `${me.y}%`, ...agentStyle(crew) } as CSSProperties}>
      <span className="cn-face"><CrewAvatar crew={crew} state={botState(crew)} /></span>
    </span>
    {apps.map((a, i) => { const p = appAt(i); const Icon = appIcon(a.key); return <span key={a.key} className="orbit-app" style={{ left: `${p.x}%`, top: `${p.y}%` }}><Icon size={13} /><em>{a.name}</em></span>; })}
    {!apps.length && <span className="orbit-app orbit-none" style={{ left: "84%", top: "50%" }}><em>No apps yet</em></span>}
  </div>;
}
