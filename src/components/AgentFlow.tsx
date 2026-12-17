import { actionName } from "../lib/plainWords";
import { ArrowDown, Bell, Brain, CalendarDays, CalendarPlus, Check, CircleDot, Clock3, CloudSun, FileText, Globe, ListChecks, ListPlus, Mail, MailPlus, MessageCircle, MessagesSquare, Newspaper, PenLine, Send, Users, X, type LucideIcon } from "lucide-react";
import type { CrewInstance } from "../types";
import { triggerLine } from "./CrewCard";
import { appReads } from "./crewWiring";
import { titles as actionTitles } from "./GoogleActionsPanel";

/** One stage of a run in three stages, live (from the backend's live cycle). */
export interface FlowStage {
  stage: "gather" | "think" | "do";
  title: string;
  source?: string | null;
  status: string;
  count?: number | null;
  lines?: string[];
  conversation?: { who: string; said: string }[];
  actions?: { op?: string; text?: string; outcome?: string }[];
}

// What each source is, what of it is read, and what a count of it is called.
const SOURCES: Record<string, { name: string; reads: string; unit: string; icon: LucideIcon }> = {
  gmail: { name: "Gmail", reads: "New emails, with their full text", unit: "emails", icon: Mail },
  calendar: { name: "Calendar", reads: "Your events in the next days", unit: "events", icon: CalendarDays },
  tasks: { name: "Tasks", reads: "Your open to-dos", unit: "tasks", icon: ListChecks },
  contacts: { name: "Contacts", reads: "Names and addresses", unit: "contacts", icon: Users },
  drive: { name: "Drive", reads: "Recently changed files", unit: "files", icon: FileText },
  weather: { name: "Weather", reads: "Today's forecast where you are", unit: "forecasts", icon: CloudSun },
  news: { name: "Mavo News", reads: "New headlines on its topics", unit: "headlines", icon: Newspaper },
  memory: { name: "What you told Mavo", reads: "Facts you asked Mavo to remember", unit: "facts", icon: Brain },
  notion: { name: "Notion", reads: "The page its job names, found and read", unit: "pages", icon: FileText },
  slack: { name: "Slack", reads: "The channel or messages its setup names", unit: "messages", icon: MessagesSquare },
  whatsapp: { name: "WhatsApp", reads: "Your recent messages", unit: "messages", icon: MessageCircle },
};
const source = (id: string) => SOURCES[id.startsWith("feeds:") ? "news" : id] ?? { name: id, reads: "", unit: "items", icon: Globe };

function actionIcon(op: string): LucideIcon {
  if (op === "gmail.send") return Send;
  if (op === "gmail.draft") return PenLine;
  if (op.startsWith("gmail.")) return MailPlus;
  if (op.startsWith("calendar.")) return CalendarPlus;
  if (op.startsWith("tasks.")) return ListPlus;
  if (op.startsWith("notion.")) return PenLine;
  return CircleDot;
}

/** What it reads and what it may do, from its access and its setup. */
function shape(crew: CrewInstance) {
  const plan = (crew.configuration_plan ?? {}) as { draft?: { requested_google_capabilities?: string[]; requested_connector_capabilities?: string[]; requested_actions?: { operation: string }[]; requested_weather?: boolean; requested_notifications?: boolean }; composition?: { agents?: { actions?: string[] }[] } };
  const draft = plan.draft ?? {};
  const caps = new Set([...(crew.permissions ?? []), ...(draft.requested_google_capabilities ?? []).map(c => "google:" + c), ...(draft.requested_connector_capabilities ?? [])]);
  const reads: string[] = [];
  for (const s of ["gmail", "calendar", "tasks", "contacts", "drive"]) if (caps.has(`google:${s}:read`)) reads.push(s);
  if ([...caps].some(c => c.startsWith("feeds:"))) reads.push("news");
  if (caps.has("weather:read") || draft.requested_weather) reads.push("weather");
  const asked = [...new Set([...(draft.requested_actions ?? []).map(a => a.operation), ...(plan.composition?.agents ?? []).flatMap(a => a.actions ?? [])])].filter(op => op && op !== "user.remind");
  // A look into an app (Search Notion, Read a Slack thread) is gathered before it decides, not
  // one of the changes it makes: shown under Gather as that app.
  for (const app of ["notion", "slack", "whatsapp"]) if (asked.some(op => op.startsWith(app + ".") && appReads(op)) || caps.has(`${app}:read`)) reads.push(app);
  reads.push("memory");  // every run has what the person told Mavo
  const acts = asked.filter(op => !appReads(op));
  const tells = caps.has("notifications:show") || !!draft.requested_notifications;
  return { reads, acts, tells };
}

const OUTCOME: Record<string, [string, string]> = { running: ["running", "Doing it"], done: ["done", "Done"], waiting: ["waiting", "Waiting for your OK"], failed: ["failed", "Not done"] };

function Mark({ status }: { status: string }) {
  if (status === "done") return <Check size={12} strokeWidth={2.5} />;
  if (status === "running") return <i className="af-spin" />;
  if (status === "waiting") return <Clock3 size={12} />;
  if (status === "failed" || status === "blocked") return <X size={12} />;
  return <CircleDot size={11} />;
}

const plural = (n: number, unit: string) => `${n} ${n === 1 ? unit.replace(/s$/, "") : unit}`;

/** A tile: a source Mavo reads, or an action Mavo takes. */
function Tile({ icon: Icon, name, sub, state, note }: { icon: LucideIcon; name: string; sub?: string; state?: string; note?: string }) {
  return <li className="af-tile" data-status={state}>
    <span className="af-tile-icon" aria-hidden="true"><Icon size={15} /></span>
    <span className="af-tile-text"><b>{name}</b>{sub && <small>{sub}</small>}</span>
    {state && <span className="af-tile-state">{note && <em>{note}</em>}<Mark status={state} /></span>}
  </li>;
}

/** Its agents and what passes between them, drawn: the gathered data goes to the planner; the
 *  planner hands its proposed changes to the checker, who answers "looks right" or what to
 *  fix; the planner's final decision goes on to be done. One that only reads: data, planner,
 *  decision. Live, the agent at work and its arrow are lit. */
export function ThinkDiagram({ checks, busy, done }: { checks: boolean; busy: "Planner" | "Checker" | null; done?: boolean }) {
  const on = (who: string) => busy === who || undefined;
  const node = (x: number, y: number, w: number, h: number, title: string, sub: string, who?: string) =>
    <g className="td-node" data-active={who ? on(who) : undefined} data-done={done || undefined}>
      <rect x={x} y={y} width={w} height={h} rx={10} />
      <text x={x + w / 2} y={y + (sub ? h / 2 - 2 : h / 2 + 4)} className="td-title">{title}</text>
      {sub && <text x={x + w / 2} y={y + h / 2 + 12} className="td-sub">{sub}</text>}
    </g>;
  const arrow = (d: string, label: string, lx: number, ly: number, active?: boolean, anchor: "middle" | "start" | "end" = "middle") =>
    <g className="td-edge" data-active={active || undefined}>
      <path d={d} markerEnd="url(#td-head)" />
      <text x={lx} y={ly} textAnchor={anchor} className="td-label">{label}</text>
    </g>;
  if (!checks) {
    return <svg className="think-diagram" viewBox="0 0 320 196" role="img" aria-label="Gathered data goes to the Planner, which decides what to tell you">
      <defs><marker id="td-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" /></marker></defs>
      {node(100, 4, 120, 30, "Gathered data", "")}
      {arrow("M160 34 L160 70", "everything Mavo read", 168, 56, busy === "Planner", "start")}
      {node(85, 72, 150, 46, "Planner", "decides what to tell you", "Planner")}
      {arrow("M160 118 L160 156", "what to tell you", 168, 141, false, "start")}
      {node(100, 158, 120, 30, "Decision", "")}
    </svg>;
  }
  return <svg className="think-diagram" viewBox="0 0 320 214" role="img" aria-label="Gathered data goes to the Planner; the Planner sends its proposed changes to the Checker, who answers that it looks right or what to fix; the Planner's final decision goes on to be done">
    <defs><marker id="td-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" /></marker></defs>
    {node(100, 4, 120, 30, "Gathered data", "")}
    {arrow("M150 34 C150 52, 80 50, 80 76", "everything read", 104, 56, busy === "Planner", "end")}
    {node(14, 78, 132, 46, "Planner", "decides what to do", "Planner")}
    {node(174, 78, 132, 46, "Checker", "reviews each change", "Checker")}
    {arrow("M146 90 C158 74, 162 74, 174 90", "proposed changes", 160, 70, busy === "Checker")}
    {arrow("M174 112 C162 128, 158 128, 146 112", "OK, or what to fix", 160, 140, false)}
    {arrow("M80 124 C80 160, 150 156, 152 174", "final decision", 96, 168, false, "end")}
    {node(100, 176, 120, 30, "Decision", "")}
  </svg>;
}

/** What each agent actually said this run, in order: a short exchange under the diagram. */
function Exchange({ talk }: { talk: { who: string; said: string }[] }) {
  if (!talk.length) return null;
  return <ul className="af-talk">{talk.map((t, i) => <li key={i} data-who={t.who.toLowerCase()}><b>{t.who}</b><span>{t.said}</span></li>)}</ul>;
}

/** How an agent made in three stages works, precisely: what starts it; each source Mavo
 *  gathers; its agents and what they hand each other; each action Mavo then takes. Live while
 *  it runs: what came in from each source, what each agent said, how each action ended. */
export function AgentFlow({ crew, stages }: { crew: CrewInstance; stages?: FlowStage[] | null }) {
  const { reads, acts, tells } = shape(crew);
  const live = !!stages?.length;
  const gather = (stages ?? []).filter(s => s.stage === "gather");
  const think = (stages ?? []).find(s => s.stage === "think");
  const doing = (stages ?? []).find(s => s.stage === "do");
  const stageStatus = (list: FlowStage[]) => !list.length ? "waiting" : list.every(s => s.status === "done" || s.status === "skipped") ? "done" : list.some(s => s.status === "running") ? "running" : list.some(s => s.status === "failed") ? "failed" : "waiting";
  const news = gather.filter(s => s.source?.startsWith("feeds:"));
  const sources = live
    ? [...gather.filter(s => !s.source?.startsWith("feeds:")).map(s => ({ id: s.source ?? "", status: s.status, count: s.count })),
       ...(news.length ? [{ id: "news", status: stageStatus(news), count: news.reduce((n, s) => n + (s.count ?? 0), 0) as number | null | undefined }] : [])]
    : reads.map(id => ({ id, status: undefined as string | undefined, count: undefined as number | null | undefined }));
  const talk = think?.conversation ?? [];
  const checker = talk.find(t => t.who === "Checker");
  const checks = acts.length > 0 || !!checker;
  const thinking = think?.status === "running";
  const latest = think?.lines?.at(-1) ?? "";
  const busy = thinking ? (/checker/i.test(latest) ? "Checker" : "Planner") : null;
  return <div className="agent-flow" data-live={live || undefined}>
    <p className="af-start"><span>Starts</span>{triggerLine(crew)}</p>
    <ol className="af-stages">
      <li data-status={live ? stageStatus(gather) : undefined}>
        <span className="af-n" aria-hidden="true">{live ? <Mark status={stageStatus(gather)} /> : 1}</span>
        <div className="af-body">
          <p className="af-head"><b>Gather</b><small>Mavo reads, no AI</small></p>
          <ul className="af-tiles">
            {sources.map(s => { const info = source(s.id); return <Tile key={s.id} icon={info.icon} name={info.name}
              sub={live && s.status === "done" && s.count != null ? plural(s.count, info.unit) : info.reads}
              state={live ? s.status : undefined} />; })}
            {!sources.length && <Tile icon={Globe} name="What the job needs" />}
          </ul>
        </div>
      </li>
      <li data-status={live ? think?.status ?? "waiting" : undefined}>
        <span className="af-n" aria-hidden="true">{live ? <Mark status={think?.status ?? "waiting"} /> : 2}</span>
        <div className="af-body">
          <p className="af-head"><b>Think</b><small>its agents decide</small></p>
          {live && think?.status === "skipped"
            ? <p className="af-note">Nothing new came in, so there was nothing to decide.</p>
            : <ThinkDiagram checks={checks} busy={busy as "Planner" | "Checker" | null} done={think?.status === "done"} />}
          <Exchange talk={talk} />
          {thinking && latest && <p className="af-now"><i className="af-spin" />{latest}</p>}
        </div>
      </li>
      <li data-status={live ? doing?.status ?? "waiting" : undefined}>
        <span className="af-n" aria-hidden="true">{live ? <Mark status={doing?.status ?? "waiting"} /> : 3}</span>
        <div className="af-body">
          <p className="af-head"><b>Do</b><small>Mavo does it, checked first</small></p>
          <ul className="af-tiles">
            {live && doing?.actions?.length
              ? doing.actions.map((a, i) => { const [state, said] = OUTCOME[a.outcome ?? ""] ?? ["waiting", ""]; const name = actionTitles[a.op ?? ""] ?? (a.op ? actionName(a.op) : "Action");
                return <Tile key={i} icon={actionIcon(a.op ?? "")} name={name} sub={a.text && a.text !== name ? a.text : undefined} state={state} note={said} />; })
              : <>
                {acts.map(op => <Tile key={op} icon={actionIcon(op)} name={actionTitles[op] ?? op} />)}
                {tells && <Tile icon={Bell} name="Tell you" sub="On your desktop, and Telegram if linked" />}
                {!acts.length && !tells && <Tile icon={Bell} name="Show you the result" sub="Here, in its room" />}
              </>}
          </ul>
          {!live && acts.length > 0 && <p className="af-note"><ArrowDown size={11} aria-hidden="true" /> Only what the planner decided. Busy times and who it writes to are checked.</p>}
        </div>
      </li>
    </ol>
  </div>;
}
