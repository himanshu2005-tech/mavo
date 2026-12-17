import { Constellation } from "./components/Constellation";
/* Design preview: every look in one page, no backend. Open /preview.html while `vite` runs.
   ?theme=light|dark picks the theme, ?view=cards|drawer|desktop|controls|setup narrows the page. */
import { LiveActions } from "./components/LiveActions";
import { DriveBot } from "./components/DriveBot";
import { TeachIt } from "./components/TeachIt";
import { TestProgress } from "./components/TestProgress";
import React from "react";
import ReactDOM from "react-dom/client";
import { CrewCard, DraftCard, NewCrewCard } from "./components/CrewCard";
import { RoomUpdate } from "./components/RoomUpdates";
import { CrewSetupCard, Celebration, CritiqueNote, TelegramRow } from "./components/CrewSetupCard";
import { ActionsPage } from "./pages/ActionsPage";
import { TaskRunCard } from "./components/TaskRunCard";
import { useAppStore } from "./store/app";
import { CrewArt, HUES, artStyle } from "./components/CrewArt";
import { DesktopUpdateCard } from "./components/DesktopUpdateCard";
import { TelegramCard } from "./components/TelegramCard";
import { identityColor, identityStyle } from "./lib/identityColors";
import { Report } from "./components/Report";
import { MissedList, OrbMenu, firstLine } from "./pages/StatusOverlay";
import { CrownAlert } from "./components/CrownAlert";
import { ModelRoles } from "./components/ModelRoles";
import { QuickCreate } from "./components/QuickCreate";
import { ActivityView, happenings } from "./pages/EmptyPages";
import { AgentInbox } from "./components/AgentInbox";
import { PageHeader } from "./components/PageHeader";
import { CrewQuickList } from "./components/CrewQuickList";
import { CrewGrants } from "./components/CrewGrants";
import { CrewFan } from "./components/CrewFan";
import { MentionText } from "./components/CrewMentions";
import { Home } from "./pages/Home";
import { AgentGraph } from "./components/AgentGraph";
import { applyAccent, applyStyle, applyTheme, type ThemeChoice } from "./lib/theme";
import type { CrewInstance, ModelRoute, Reminder, TaskRun } from "./types";
import { AgentLife } from "./components/AgentLife";
import { AgentPanel } from "./components/GraphPanels";
import { api } from "./lib/api";
import { AgentBot } from "./components/AgentBot";
import { LibraryPage } from "./pages/LibraryPage";
import { MavoMark } from "./components/MavoMark";
import { Thinking } from "./pages/ChatPage";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/bricolage-grotesque";
import "./styles.css";
import "./assistant.css";
import "./finish.css";
import "./map-style.css";
import "./overlay-style.css";
import "./mcp-connectors.css";  // Notion, Slack (MCP) on Connect
import "./action-rules.css";  // Actions: the default and each Crew for one action
// Selects and the model list, the Agents map, the chat history popup (glass.css carried
// these in; the app no longer loads glass.css itself).
import "./dropdowns.css";
import "./map-workspace.css";
import "./chat-simplicity.css";
import "./setup-card.css";  // the agent setup card, after the older styles
import "./theme.css";
import "./shell.css";
import "./constellation.css";
import "./bento.css";

const query = new URLSearchParams(window.location.search);
applyTheme((query.get("theme") as ThemeChoice) ?? "dark");
applyAccent();
applyStyle();
const view = query.get("view") ?? "all";

const SAMPLE = `Checked **placements.haveloc.com**. The portal currently displays **108 Jobs Listed**.

Please note: The **Location** field is not visible in the main table view on this page.

Based on the "Job Posted Date" column, the most recent newly posted listings visible are:

1. **Job Title:** CEI INDIA for BTech 2027 batch
   **Company:** CEI INDIA PRIVATE LIMITED
   **Posted Date:** 2 Nov 2026
   **Status:** Open For Applications

2. **Job Title:** Hut Labs : B.Tech 2027 POB
   **Company:** HuT Labs
   **Posted Date:** 31 Oct 2026

Other active listings on this page span from 28 Oct 2026 back to 29 Sept 2026.`;

const crew = (template: string, name: string, extra: Partial<CrewInstance> = {}) => ({
  id: template, name, template_id: template, status: "active", is_running: true, runtime_state: "waiting", trigger_type: "interval",
  review_interval_minutes: 30, responsibilities: "x", configuration_plan: null, permissions: [], resources: [], daily_triggers: [], ...extra,
}) as unknown as CrewInstance;

const NAMES: Record<string, string> = { schedule: "Meal reminders", communication: "Important mail", computer: "PC health", coding: "Repo watcher", health: "Health check-in", fitness: "Workout plan", learning: "Study buddy", research: "Paper tracker", project: "Launch board", files: "Downloads tidy", operator: "Placements watch", travel: "Trip planner", home: "Home routine", wellbeing: "Evening wind-down", "personal-admin": "Bills & forms" };
const NEWS = `- UK data centres' emissions could double by 2030 — The Guardian
- New benchmark tests how well AI agents follow governance rules — arXiv
- Survey: most graduate courses still skip hands-on AI training — Nature`;
const reminder: Reminder = { id: "1", crew_id: "research", crew_name: "AI News", message: NEWS, scheduled_for: new Date(Date.now() - 4 * 60000).toISOString(), kind: "crew_update" } as Reminder;

function Cards() {
  return <div className="crew-grid">
    <NewCrewCard onClick={() => undefined} />
    <DraftCard crew={crew("research", "Paper tracker", { status: "draft" })} onContinue={() => undefined} onDiscard={() => undefined} />
    {Object.keys(HUES).map((t, i) => <CrewCard key={t} crew={crew(t, NAMES[t], { is_running: i % 4 !== 3, runtime_state: i % 5 === 2 ? "needs_input" : "waiting" })} busy={false} onOpen={() => undefined} onToggle={() => undefined} />)}
  </div>;
}

function Drawer() {
  return <div style={{ width: 680, background: "var(--background)", borderRadius: 24, overflow: "hidden", boxShadow: "var(--shadow-card), inset 0 0 0 1px var(--border)" }}>
    <div className="drawer-art" style={artStyle("operator")}><CrewArt template="operator" /></div>
    <div className="crew-detail">
      <h2 className="text-[24px] font-semibold tracking-[-0.024em] text-zinc-50">Placements watch</h2>
      <p className="mt-1.5 flex items-center gap-3 text-[13px] text-zinc-500">Every 30 min <span className="badge badge-green">Running</span></p>
      <div className="mt-7"><h3 className="mb-3 text-[13px] font-semibold text-zinc-300">Latest report</h3><Report text={SAMPLE} /></div>
    </div>
  </div>;
}

function Desktop() {
  return <div className="space-y-4"><Orbs /><Pill />{CardOnly()}</div>;
}

function Orbs() {
  const mark = <MavoMark className="orb-mark"/>;
  return <div className="orbs" style={{ display: "flex", gap: 24, padding: 16 }}>{["idle", "running", "attention", "paused", "offline"].map(state =>
    <button key={state} className="status-orb" data-state={state} data-muted="false" title={state}>{mark}<span className="orb-dot" /></button>)}
    <button className="status-orb" data-state="idle" data-muted="true">{mark}<span className="orb-dot" /><span className="orb-badge">15m</span></button></div>;
}

function Pill() {
  return <div style={{ width: 380, height: 72 }} className="pill-stage"><button className="pill"><span className="pill-mark"><MavoMark className="orb-mark"/></span><span className="pill-text"><b>AI News</b><span>{firstLine(NEWS)}</span></span><span className="pill-time">4m</span></button></div>;
}


const MAIL_LATEX = String.raw`\section{Inbox Summary}
\begin{itemize}
    \item \textbf{From:} Team Unstop
    \textbf{Subject:} You're Missing Out on an Exciting AWS Opportunity!
    \textbf{Key Point:} An AWS-related opportunity requiring action is available.
    \textbf{Action:} Review the email for details and apply or register if interested.

    \item \textbf{From:} Internshala
    \textbf{Subject:} Update: You are about to lose this opportunity | Confirm your spot
    \textbf{Key Point:} A previously secured internship requires immediate confirmation.
    \textbf{Deadline:} Immediate action required.

    \item \textbf{From:} Rohit Vishnu Y / LinkedIn
    \textbf{Subject:} I want to connect
    \textbf{Action:} Decide whether to accept the LinkedIn connection.
\end{itemize}
Note: The Internshala "confirm your spot" email likely has a tight deadline; please review that first.`;
function MailReport() {
  (api as unknown as Record<string, unknown>).telegram = async () => ({ connected: query.get("tg") === "on", linked: query.get("tg") === "on", alerts: true, bot_username: "my_mavo_bot", bot_name: null, chat_name: null, link_url: null });
  const r = { ...reminder, crew_name: "Summarise my emails", message: MAIL_LATEX } as Reminder;
  return <div style={{ display: "flex", gap: 24, alignItems: "flex-start" }}>
    <div style={{ width: 470, height: 460 }} className="toast-stage mail-alert"><section className="toast-shell"><DesktopUpdateCard reminder={r} busy={false} onDismiss={() => undefined} onOpen={() => undefined} onClose={() => undefined} onSpeak={() => undefined} onSetupTelegram={() => undefined} /></section></div>
    <div className="mail-chat surface" style={{ width: 720, padding: 20 }}><Report compact truncate={false} text={MAIL_LATEX} /></div>
  </div>;
}

function TelegramView() {
  const stage = query.get("stage") ?? "new";
  const base = { connected: false, linked: false, alerts: true, bot_name: null, bot_username: null, chat_name: null, link_url: null };
  const status = stage === "new" ? base : stage === "start" ? { ...base, connected: true, bot_name: "My Mavo", bot_username: "my_mavo_bot", link_url: "https://t.me/my_mavo_bot?start=482913", link_code: "482913" } : { ...base, connected: true, linked: true, bot_username: "my_mavo_bot", chat_name: "Asha" };
  (api as unknown as Record<string, unknown>).telegram = async () => status;
  useAppStore.setState({ crew: [{ id: "m", name: "Momentum Spark" }] as never });
  return <div className="tg-preview" style={{ width: 560 }}><TelegramCard /></div>;
}

function TelegramRowView() {
  const linked = { connected: true, linked: true, alerts: false, bot_name: null, bot_username: "my_mavo_bot", chat_name: null, link_url: null };
  const crew = { id: "c", configuration_plan: { draft: { requested_telegram: true } } } as unknown as CrewInstance;
  return <div className="tg-row-preview surface" style={{ width: 620, padding: 12 }}><div className="list-card">
    <div className="list-row"><div className="flex-1"><p className="text-[14px] text-zinc-50">Tell me on my desktop</p><p className="text-[12px] text-zinc-500">New results show on the Mavo icon.</p></div><button className="resource-switch" role="switch" aria-checked="true"><span /></button></div>
    <TelegramRow crew={crew} alerts initial={linked} />
  </div></div>;
}

/** A recorded one-time task (its card in the chat, and its alert), from /snap/*.json: what the
 *  person sees while it works. The page is given the files by whoever opens it. */
function TrailView() {
  const [runs, setRuns] = React.useState<TaskRun[]>([]);
  const [alert, setAlert] = React.useState<Reminder | null>(null);
  React.useEffect(() => {
    void fetch("/snap/tasks.json").then(r => r.json()).then(setRuns).catch(() => undefined);
    void fetch("/snap/reminder.json").then(r => r.ok ? r.json() : null).then(setAlert).catch(() => undefined);
  }, []);
  return <div style={{ display: "flex", gap: 32, alignItems: "flex-start" }}>
    <div className="chat-column" style={{ width: 720 }}>{runs.map(run => <TaskRunCard key={run.id} run={run} />)}</div>
    {alert && <div style={{ width: 400, height: 520 }} className="toast-stage"><section className="toast-shell">
      <DesktopUpdateCard reminder={alert} busy={false} onDismiss={() => undefined} onOpen={() => undefined} onClose={() => undefined} />
    </section></div>}
  </div>;
}

function OrbsView() {
  const seeds = ["mavo", "credits", "meet", "news", "pc", "quote"];
  const states = ["ready", "working", "needs", "stopped"] as const;
  return <div className="orbs-preview" style={{ display: "grid", gridTemplateColumns: "repeat(6, 72px)", gap: 18, padding: 18 }}>
    {states.flatMap(state => seeds.map((seed, i) => <span key={state + seed} className="map-face has-bot" style={{ width: 72, height: 72, ...identityStyle(identityColor(`crew:${seed}${i}`)) }}><AgentBot seed={seed} state={state} /></span>))}
  </div>;
}

function CardOnly() {
  return <div style={{ width: 400, height: 360 }} className="toast-stage"><section className="toast-shell">
    <DesktopUpdateCard reminder={reminder} busy={false} onDismiss={() => undefined} onOpen={() => undefined} onClose={() => undefined} onSpeak={() => undefined} />
  </section></div>;
}

function Controls() {
  return <div className="space-y-5" style={{ width: 460 }}>
    <div className="flex flex-wrap items-center gap-3"><button className="btn-primary">Add Crew</button><button className="btn-secondary">Try it first</button><button className="btn-quiet">Details</button><button className="btn-secondary btn-stop">Stop</button></div>
    <div className="segmented"><button aria-pressed>Crew</button><button>Timeline</button><button>Activity</button></div>
    <input className="form-control" placeholder="Describe what you need" /><select className="form-control"><option>AIRouter default</option></select>
    <div className="list-card"><div className="list-row"><div className="flex-1"><p className="text-[14px] text-zinc-50">Tell me on my desktop</p><p className="text-[12px] text-zinc-500">New results show on the Mavo icon.</p></div><button className="resource-switch" role="switch" aria-checked="true"><span /></button></div>
      <div className="list-row"><div className="flex-1"><p className="text-[14px] text-zinc-50">Open and read placements.haveloc.com</p></div><button className="resource-switch" role="switch" aria-checked="false"><span /></button></div></div>
    <div className="notice">Looks signed out. Sign in once and the Crew keeps working.</div>
    <div className="signin-panel"><h4 className="text-[15px] font-semibold text-zinc-50">Please sign in</h4><p className="mt-1 text-[13px] text-zinc-400">placements.haveloc.com is open in Mavo's browser.</p></div>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" defaultChecked /> A checkbox</label>
  </div>;
}

/* The card shown in chat while a Crew is set up. Needs the API mocked (see the Playwright check). */
function Setup() {
  useAppStore.setState({ routes: [{ id: "r1", name: "Agent", provider: "ollama", model: "m" }] as never });
  const action = (operation: string) => ({ operation, reason: "Read", folders: [], domains: ["airouter.in"], apps: [], recipients: [] });
  const draft = {
    id: "air", name: "AIRouter Credits Watch", template_id: "operator", status: "draft", route_id: null, is_running: false, permissions: ["model:invoke"],
    responsibilities: "Check the AIRouter credits balance on airouter.in.", trigger_type: "interval", review_interval_minutes: 30,
    configuration_plan: { phase: "needs_access", questions: [], ...(query.get("testing") ? { first_run: { status: "running", tested_with: "sample" } } : {}), draft: {
      name: "AIRouter Credits Watch", template_id: "operator", responsibilities: "Check the AIRouter credits balance on airouter.in.", trigger_type: "interval", review_interval_minutes: 30,
      requested_google_capabilities: [], requested_google_resources: [], requested_actions: ["browser.open", "browser.read", "browser.navigate"].map(action),
      requested_notifications: true, requested_device_metrics: false, requested_weather: false, daily_call_limit: 48, max_model_calls: 5,
    } },
  } as unknown as CrewInstance;
  (api as unknown as Record<string, unknown>).actionPolicies = async () => ({ paused: false, actions: [] });
  (api as unknown as Record<string, unknown>).telegram = async () => null;
  return <div className="setup-preview" style={{ width: 680 }}><CrewSetupCard crew={draft} onRefine={() => undefined} /></div>;
}

/* A computer agent that frees space: the setup card as the person meets it. ?fix shows a critic
   that disagreed. */
function Sweep() {
  useAppStore.setState({ routes: [{ id: "r1", name: "Agent", provider: "ollama", model: "m" }] as never });
  const fix = !!query.get("fix");
  const job = "Every 5 hours, delete your temp files older than a day and empty the Recycle Bin, then tell you how much space was freed.";
  const draft = {
    id: "sweep", name: "Temp Sweep", template_id: "computer", status: "draft", route_id: null, is_running: false, permissions: ["model:invoke"],
    responsibilities: job, trigger_type: "interval", review_interval_minutes: 300,
    configuration_plan: { phase: "needs_access", questions: [], draft: {
      name: "Temp Sweep", template_id: "computer", responsibilities: job, trigger_type: "interval", review_interval_minutes: 300,
      requested_google_capabilities: ["gmail:read"], requested_google_resources: [], requested_actions: [],
      requested_notifications: true, requested_device_metrics: true, requested_weather: false, daily_call_limit: 10, max_model_calls: 5,
      device_monitor: { kind: "storage", drive: "C:", notifications: "each_check", min_free_gb: 5, clean_temp_days: 1, empty_recycle_bin: true },
      critique: fix ? { verdict: "fix", covered: [], issues: ["It reads your mail, which it never needs"], revised: true }
        : { verdict: "pass", covered: ["Frees space every 5 hours", "Says how much it freed"], issues: [], revised: true },
    } },
  } as unknown as CrewInstance;
  (api as unknown as Record<string, unknown>).actionPolicies = async () => ({ paused: false, actions: [] });
  (api as unknown as Record<string, unknown>).telegram = async () => null;
  return <div className="setup-preview" style={{ width: 460 }}><CrewSetupCard crew={draft} onRefine={() => undefined} /></div>;
}

/* A Crew that builds things: its tools are one switch. Needs the API mocked. */
function Blender() {
  useAppStore.setState({ routes: [{ id: "r1", name: "Agent", provider: "ollama", model: "m" }] as never });
  const action = (operation: string) => ({ operation, reason: "Build", folders: [], domains: [], apps: operation === "project.run" ? ["blender.exe"] : [], recipients: [] });
  const draft = {
    id: "drone", name: "Blender Drone Builder", template_id: "operator", status: "draft", route_id: null, is_running: false, permissions: ["model:invoke"],
    responsibilities: "Build a drone model in Blender and open it.", trigger_type: "manual", review_interval_minutes: 30,
    configuration_plan: { phase: "needs_access", questions: [], draft: {
      name: "Blender Drone Builder", template_id: "operator", responsibilities: "Build a drone model in Blender and open it.", trigger_type: "manual", review_interval_minutes: 30,
      requested_google_capabilities: [], requested_google_resources: [], requested_actions: ["project.create", "project.write", "project.read", "project.run"].map(action),
      requested_notifications: true, requested_device_metrics: false, requested_weather: false, daily_call_limit: 24, max_model_calls: 8,
    } },
  } as unknown as CrewInstance;
  (api as unknown as Record<string, unknown>).actionPolicies = async () => ({ paused: false, actions: [] });
  (api as unknown as Record<string, unknown>).telegram = async () => null;
  return <div className="setup-preview" style={{ width: 680 }}><CrewSetupCard crew={draft} onRefine={() => undefined} /></div>;
}

/* The Actions page itself. Needs the API mocked. */
function ActionsView() {
  useAppStore.setState({ crew: [crew("operator", "Blender Drone Builder")] as never, setupDrafts: [] as never });
  return <div style={{ width: 980 }}><ActionsPage /></div>;
}

/* One-time tasks as they look in the chat: working, done, needing the person. */
function TaskCards() {
  const base = { id: "t", title: "Microsoft Form", result: null, error: null, used_calls: 3, budget_calls: 15, conversation_id: "c", created_at: "2026-11-04T05:00:00Z", finished_at: null } as const;
  return <div style={{ width: 680, display: "grid", gap: 16 }}>
    <TaskRunCard run={{ ...base, status: "running", steps: [{ id: "a", title: "Create the form", kind: "agent", status: "running" }, { id: "b", title: "Check the fields", kind: "helper", status: "waiting" }] }} />
    <TaskRunCard run={{ ...base, id: "u", title: "Latest Python version", status: "done", used_calls: 5, budget_calls: 10, result: "3.15.2", steps: [{ id: "a", title: "Read python.org", kind: "agent", status: "done" }, { id: "b", title: "Double-check", kind: "helper", status: "done" }] }} />
    <TaskRunCard run={{ ...base, id: "n", title: "Microsoft Form", status: "needs_you", used_calls: 0, steps: [{ id: "a", title: "Create the form", kind: "agent", status: "blocked", question: "Turn on in Actions (Defaults): Open page, Read page. Tip: Set all, then without limits, lets one-time tasks run without asking." }] }} />
  </div>;
}

const MATH = String.raw`Compound interest on ₹10,000 at 8% for 5 years:

$$A = P\left(1 + \frac{r}{n}\right)^{nt} = 10000\,(1.08)^5 \approx 14{,}693$$

\begin{tabular}{lrr}
\hline
Year & Balance & Interest \\
\hline
1 & ₹10,800 & ₹800 \\
3 & ₹12,597 & ₹933 \\
5 & ₹14,693 & ₹1,088 \\
\end{tabular}`;

function BuildCards() {
  const folder = "C:\\Users\\himan\\Documents\\Mavo Projects\\expense-todo";
  const steps = ["Architect designs it", "Coder writes it", "Mavo saves the files", "Tester tries it in a browser", "Reviewer checks it", "Debugger fixes what was found", "Mavo saves the fixes", "Tester tries it again"]
    .map((title, i) => ({ id: "s" + i, title, kind: (i % 4 < 2 ? "helper" : "skill") as "helper" | "skill", status: "done" as const }));
  const result = `Built in ${folder}. Open ${folder}\\index.html in your browser to use it.\nTEST: passed.\n- The page opened and shows content.\n- Typing an item and pressing Enter (or Add) put it on the page.\n- After a reload the item is still there.\n- Pressed each of its 5 buttons once.`;
  const run = { id: "b", title: "Build: Expense Todo", status: "done", result, error: null, used_calls: 4, budget_calls: 8, conversation_id: "c", created_at: "", finished_at: null, steps } as TaskRun;
  const team = ["React/UI developer", "Feed normalizer specialist", "Accessibility & semantics reviewer", "Production/edge-case reviewer", "Integration fixer", "Tester"];
  const working = { ...run, id: "w", title: "Build: MultiFeed News", status: "running", result: null, used_calls: 2, budget_calls: 23, steps: [
    { id: "lead", title: "Lead picked the team", kind: "helper", status: "done", team, thinking: [
      { label: "Goal", text: "A React page that merges several RSS feeds into one list, newest first, with search and per-source filters." },
      { label: "Given", text: "React was asked for, so the pinned CDN builds in one index.html; feeds must be added and removed by the person." },
      { label: "Approach", text: "One developer writes the app; a feed specialist normalises dates and titles; two reviewers cover accessibility and failure cases." },
      { label: "Risks", text: "A feed can be slow, malformed or blocked, so every source needs its own error state and a retry." },
      { label: "Check", text: "Adding a feed, removing it, reload keeps it, and a failed feed never breaks the rest." },
    ] },
    { id: "build1", title: "React/UI developer writes it, with every feed normalised into one clean, searchable list", kind: "helper", status: "running" },
  ] } as TaskRun;
  return <div className="build-preview grid gap-4" style={{ width: 640 }}><TaskRunCard run={working} /><TaskRunCard run={run} /></div>;
}

function MathCard() {
  const r = { ...reminder, crew_name: "Finance Tutor", message: MATH } as Reminder;
  return <div style={{ width: 400, height: 380 }} className="toast-stage math-card"><section className="toast-shell">
    <DesktopUpdateCard reminder={r} busy={false} onDismiss={() => undefined} onOpen={() => undefined} onClose={() => undefined} onSpeak={() => undefined} />
  </section></div>;
}

function Missed() {
  const at = (minutes: number) => new Date(Date.now() - minutes * 60000).toISOString().replace("Z", "");
  const items = [
    { ...reminder, id: "m1", crew_name: "News Watch", message: "Three new stories: RBI holds rates; ISRO's next launch window; monsoon withdraws early.", scheduled_for: at(190) },
    { ...reminder, id: "m2", crew_name: "Inbox Summary", message: "2 new job emails: a Frontend Engineer role at Zepto, and an interview slot from Razorpay.", scheduled_for: at(95) },
    { ...reminder, id: "m3", crew_name: "AI Study Sync", message: "Study block 18:00–19:30 is on your calendar: read the CogAgent paper, section 3.", scheduled_for: at(32) },
  ] as Reminder[];
  return <div className="missed-preview orb-menu-stage" style={{ width: 320, height: 400, padding: 8 }}>
    <MissedList items={items} busy={false} error={null} onBack={() => undefined} onClear={() => undefined} onOpen={() => undefined} />
  </div>;
}

function QuickCrew() {
  const soon = (minutes: number) => new Date(Date.now() + minutes * 60000).toISOString().replace("Z", "");
  const base = { template_id: "research", responsibilities: "", autonomy_mode: "reactive", status: "active", provider: "airouter", model: "m", route_id: "r", max_model_calls: 4, schedule_time: null, reminder_text: null, resources: [], permissions: [], triggers: [], created_at: "", updated_at: "", is_running: true, runtime_state: "waiting", review_interval_minutes: 30, daily_call_limit: 96, daily_calls_used: 0, trigger_type: "interval", last_runtime_error: null };
  const crews = [
    { ...base, id: "a", name: "World News Watch", next_run_at: soon(12) },
    { ...base, id: "b", name: "Placements Job Watch", next_run_at: soon(41), configuration_plan: { upstream: ["c"] } },
    { ...base, id: "c", name: "Inbox Summary", trigger_type: "gmail_message", next_run_at: null },
    { ...base, id: "d", name: "Battery Watch", template_id: "computer", runtime_state: "needs_input", next_run_at: null, last_runtime_error: "Allow device metrics in Edit to monitor this computer." },
    { ...base, id: "e", name: "AI Study Sync", is_running: false, next_run_at: null },
  ] as unknown as CrewInstance[];
  const fan = (list: CrewInstance[], name: string) => <div className={"fan-preview " + name} style={{ position: "relative", width: 300, height: 300, borderRadius: 16, background: "linear-gradient(135deg,#3a6fd8,#1b3b8f)" }}>
    <CrewFan initial={list} width={300} height={300} onList={() => undefined} onOpen={() => undefined} />
    <div style={{ position: "absolute", right: 10, bottom: 10, width: 40, height: 40, borderRadius: "50%", background: "#161615", display: "grid", placeItems: "center", color: "#f4f2ed", fontWeight: 700, zIndex: 3 }}>M</div>
  </div>;
  const more = [...crews, { ...crews[0], id: "f", name: "Battery Watch 2", template_id: "computer", runtime_state: "working" } as CrewInstance];
  return <div style={{ display: "flex", gap: 32, alignItems: "flex-start", flexWrap: "wrap" }}>
    {fan(crews.slice(0, 3), "fan-three")}
    {fan(more, "fan-six")}
    <div className="quick-preview orb-menu-stage" style={{ width: 320, height: 400, padding: 8 }}><CrewQuickList initial={crews} onBack={() => undefined} onOpen={() => undefined} /></div>
    <div className="grants-preview" style={{ width: 520 }}><div className="notice" role="status">{crews[3].last_runtime_error}<CrewGrants crew={crews[3]} /></div></div>
  </div>;
}

/** The desktop widget at its real window sizes, over a wallpaper: the menu, the agents, missed. */
function Widget() {
  const soon = (minutes: number) => new Date(Date.now() + minutes * 60000).toISOString();
  const base = { template_id: "research", responsibilities: "", autonomy_mode: "reactive", status: "active", provider: "airouter", model: "m", route_id: "r", max_model_calls: 4, schedule_time: null, reminder_text: null, resources: [], permissions: [], triggers: [], created_at: "", updated_at: "", is_running: true, runtime_state: "waiting", review_interval_minutes: 30, daily_call_limit: 96, daily_calls_used: 0, trigger_type: "interval", last_runtime_error: null };
  const crews = [
    { ...base, id: "a", name: "Inbox Summary", next_run_at: soon(12), last_run_at: soon(-18) },
    { ...base, id: "b", name: "Placements Job Watch", review_interval_minutes: 60, next_run_at: soon(41), last_run_at: soon(-19) },
    { ...base, id: "c", name: "Instant Mail Alert", trigger_type: "gmail_message", next_run_at: null },
    { ...base, id: "d", name: "Battery Watch", template_id: "computer", runtime_state: "needs_input", next_run_at: null },
    { ...base, id: "f", name: "Temp & Drive Cleanup", runtime_state: "working", next_run_at: null },
    { ...base, id: "e", name: "Sleep Before Lunch", is_running: false, next_run_at: null },
  ] as unknown as CrewInstance[];
  const missed = [
    { id: "1", crew_id: "a", crew_name: "Inbox Summary", message: "3 important mails: placement drive on Friday, a bill due, and a reply from Prof. Rao.", scheduled_for: soon(-95), kind: "crew_update" },
    { id: "2", crew_id: "d", crew_name: "Battery Watch", message: "Battery fell 18% in an hour while idle.", scheduled_for: soon(-240), kind: "crew_update" },
  ] as unknown as Reminder[];
  const orb = (state = "running") => <div className="orb-foot"><span /><div className="orb-slot"><button className="status-orb" data-state={state}><MavoMark className="orb-mark"/><span className="orb-dot" /></button></div></div>;
  const frame = (w: number, h: number, body: React.ReactNode, name: string, state = "running") => <div className={"widget-preview " + name} style={{ width: w, height: h, borderRadius: 4, background: "linear-gradient(160deg,#2b4f86,#122444 60%,#0b1427)" }}>
    <div className="orb-menu-stage" style={{ height: h }}>{body}{orb(state)}</div></div>;
  const noop = () => undefined;
  return <div style={{ display: "flex", gap: 32, alignItems: "flex-end" }}>
    {frame(248, 336, <OrbMenu onNew={noop} headline="Placements Job Watch is working" tone="busy" running={5} missed={2} pending={1} needs={[{ id: "d", name: "Battery Watch", reason: "Allow device metrics in Edit to monitor this computer." }]} onNeed={noop} muted={false} confirmQuit={false} onOpen={noop} onAgents={noop} onMissed={noop} onAttention={noop} onMute={noop} onUnmute={noop} onAskQuit={noop} onQuit={noop} />, "w-menu", "working")}
    <div className="w-idle" style={{ width: 60, height: 60, display: "grid", placeItems: "center", background: "#1b3b6f" }}><button className="status-orb" data-state="working"><b style={{ color: "#f4f2ed" }}>M</b><span className="orb-dot" /></button></div>
    {frame(320, 400, <CrewQuickList initial={crews} onBack={noop} onOpen={noop} />, "w-agents")}
    {frame(320, 400, <MissedList items={missed} busy={false} error={null} onBack={noop} onClear={noop} onOpen={noop} />, "w-missed")}
    {frame(380, 520, <QuickCreate onBack={noop} onOpen={noop} initial={{ lines: [{ who: "you", text: "tell me when iphone 17 gets cheap" }, { who: "mavo", text: "Should I alert you when the 256 GB iPhone 17 drops below ₹70,000?" }, { who: "you", text: "ok" }, { who: "mavo", text: "I've drafted a price watch for the 256 GB iPhone 17. It checks Indian stores every 6 hours." }], setup: { id: "x", name: "iPhone Price Watch", status: "draft", ready: true, questions: [], job: "Every 6 hours, I'll search Amazon.in, Flipkart and Croma for the 256 GB iPhone 17 and tell you when a listing is below ₹70,000.", reads: [], does: ["Search the web", "Open websites", "Read pages", "Send you alerts"] } }} />, "w-create")}
    {frame(248, 336, <OrbMenu headline="Muted · 14:02" tone="warn" running={5} missed={0} pending={0} onNeed={noop} muted confirmQuit onOpen={noop} onAgents={noop} onMissed={noop} onAttention={noop} onMute={noop} onUnmute={noop} onAskQuit={noop} onQuit={noop} />, "w-muted")}
  </div>;
}

/** What happened, inside the settings sheet, with a few real-looking events. */
function Happened() {
  const at = (min: number) => new Date(Date.now() - min * 60000).toISOString();
  const act = (o: Record<string, unknown>) => ({ id: Math.random().toString(36).slice(2), crew_id: "jobs", crew_name: "Placements Job Watch", source: "crew", operation: "browser.read", arguments: {}, status: "completed", result: null, error: null, finished_at: null, ...o });
  const list = happenings([
    act({ operation: "browser.open", arguments: { url: "https://jobs.example.com/listings" }, created_at: at(40) }),
    act({ operation: "browser.read", status: "failed", error: "Open a page in Mavo's browser first", created_at: at(41) }),
    act({ operation: "browser.click", status: "failed", error: "Open a page in Mavo's browser first", created_at: at(42) }),
    act({ crew_id: "inbox", crew_name: "Inbox Summary", operation: "gmail.archive", created_at: at(95) }),
    act({ crew_id: "clean", crew_name: "Temp & Drive Cleanup", operation: "files.backup", arguments: { folder: "~/Projects/site" }, created_at: at(160) }),
  ] as never, [{ id: "r1", crew_id: "news", crew_name: "News Watch", status: "failed", error: "The model took too long to answer.", result: null, created_at: at(1500) } as never],
  [{ id: "m1", crew_id: "inbox", crew_name: "Inbox Summary", message: "3 important mails: placement drive Friday, a bill due, a reply from your professor.", scheduled_for: at(60) } as never]);
  React.useLayoutEffect(() => { useAppStore.setState({ crew: [{ id: "jobs" }, { id: "inbox" }, { id: "clean" }, { id: "news" }] as never }); }, []);
  return <div className="happened-preview workspace-sheet" style={{ width: 1000, height: 820 }}><div className="workspace-body">
    <PageHeader eyebrow="Agents" title="What happened" description="What your agents have done." />
    <div className="page-content"><div className="narrow"><ActivityView initial={list} /></div></div></div></div>;
}

/** The Chat tab: your agents talking with you. */
function InboxView() {
  const ago = (min: number) => new Date(Date.now() - min * 60000).toISOString();
  React.useLayoutEffect(() => {
    useAppStore.setState({ crew: [
      { id: "inbox", name: "Inbox Summary", template_id: "communication", status: "active", configuration_plan: {}, permissions: [] },
      { id: "quotes", name: "Motivational Quotes", template_id: "wellbeing", status: "active", configuration_plan: {}, permissions: [], max_model_calls: 1, daily_call_limit: 48,
        question: "This follow-up needs a remaining session model-call budget. Adjust this Crew's access settings or tell it another way to proceed." },
      { id: "lead", name: "Channel Lead", template_id: "operator", status: "active", configuration_plan: { leads_team: true, members: [] }, permissions: [],
        question: "Today's video is ready: publish it as public, or keep it unlisted for a day?",
        held: { kind: "ask", from: "Channel Lead", at: ago(5), result: "Script tightened once; thumbnail done." } },
    ] as never });
  }, []);
  const updates = [
    { id: "1", crew_id: "inbox", crew_name: "Inbox Summary", kind: "crew_update", scheduled_for: ago(240), message: "3 important mails today: the placement drive moved to Friday, your electricity bill is due on the 12th, and Prof. Rao replied about the project." },
    { id: "2", crew_id: "lead", crew_name: "Channel Lead", kind: "crew_update", scheduled_for: ago(30), message: "Today's topic: laptop battery myths. Script is written and checked." },
    { id: "3", crew_id: "build-1", crew_name: "Build: RSS Feed Reader", kind: "crew_update", scheduled_for: ago(26), message: "Built in ~/Documents/Mavo Projects/rss-feed-reader. Open index.html in your browser to use it. TEST: problems found. The page shows content. Typing a feed address and pressing Enter or Add did nothing on the first try. Buttons respond once. The search box filters titles but not descriptions. Everything else works: feeds load, the list scrolls, and settings are saved after a reload." },
    { id: "4", crew_id: "lead", crew_name: "Channel Lead", kind: "crew_update", scheduled_for: ago(24), message: "Thumbnail is done too." },
  ];
  const asks = { inbox: { name: "Inbox Summary", items: [
    { id: "q1", question: "What did Prof. Rao say?", answer: "He approved the topic and wants a draft by next Wednesday.", pending: false, at: ago(200) },
  ] } };
  return <div className="inbox-preview chat-dock" style={{ width: 420, height: 860, display: "flex" }}><div className="chat-dock-inner"><AgentInbox initial={{ updates, asks } as never} /></div></div>;
}

function Swarm({ n }: { n: number }) {
  const names = ["News Watch", "Inbox Summary", "Placements Job Watch", "Battery Watch", "Temp Cleaner", "Study Sync", "Price Tracker", "Weather Brief", "Repo Watch", "Paper Digest"];
  const kinds = ["research", "communication", "operator", "computer", "files", "learning", "travel", "coding"];
  const states = ["waiting", "waiting", "waiting", "working", "needs_input"];
  const crews = Array.from({ length: n }, (_, i) => ({
    id: `agent-${i}-${(i * 2654435761 >>> 0).toString(36)}`, name: `${names[i % names.length]} ${i + 1}`, template_id: kinds[i % kinds.length],
    status: "active", is_running: i % 13 !== 5, runtime_state: states[i % states.length], trigger_type: "interval",
    next_run_at: null, configuration_plan: i === 2 ? { upstream: ["agent-1-" + (2654435761 >>> 0).toString(36)] } : {},
  })) as unknown as CrewInstance[];
  return <div className={"swarm-preview swarm-" + n} style={{ position: "relative", width: 1920, height: 1032, overflow: "hidden", background: "linear-gradient(135deg,#2c5bd0,#0f2a78)" }}>
    <CrewFan initial={crews} width={1920} height={1032} core={{ x: 1862, y: 974 }} onList={() => undefined} onOpen={() => undefined} onClose={() => undefined} />
    <div style={{ position: "absolute", left: 1842, top: 954, width: 40, height: 40, borderRadius: "50%", background: "#161615", display: "grid", placeItems: "center", color: "#f4f2ed", fontWeight: 700, zIndex: 3 }}>M</div>
  </div>;
}

function Mentions() {
  const names = ["Lunch Reminder", "Wind Down", "Inbox Summary"];
  const typed = "Create a new agent called Wind Down: whenever my @Lunch Reminder works, put my laptop to sleep and tell @Inbox Summary";
  return <div className="mentions-preview" style={{ width: 760, display: "grid", gap: 24 }}>
    <div className="flex justify-end"><div className="message-content message-user max-w-[80%] whitespace-pre-wrap text-[14px] leading-6"><MentionText text={typed} names={names} /></div></div>
    <div className="composer flex items-end gap-3 p-2.5">
      <div className="mention-field relative min-w-0 flex-1"><div aria-hidden="true" className="mention-mirror px-2 py-2 text-sm"><MentionText text={typed + "\n"} names={names} /></div>
        <textarea readOnly rows={2} value={typed} className="mention-input relative block min-h-10 w-full resize-none bg-transparent px-2 py-2 text-sm outline-none" /></div>
    </div>
  </div>;
}

function HomeView() {
  const soon = new Date(Date.now() + 14 * 60000).toISOString();
  const at = (min: number) => new Date(Date.now() + min * 60000).toISOString();
  const crews = [
    crew("communication", "Inbox Summary", { id: "inbox", responsibilities: "Summarise new important mail every morning and flag anything urgent.", trigger_type: "daily", schedule_time: "08:00", next_run_at: at(300), last_run_at: at(-1140), permissions: ["google:gmail:read", "google:gmail:body", "notifications:show"] }),
    crew("communication", "Urgent Mail Alert", { id: "urgent", responsibilities: "Alert me the moment an urgent mail lands.", trigger_type: "gmail_message", permissions: ["google:gmail:read", "notifications:show"] }),
    crew("schedule", "Lunch Reminder", { id: "lunch", responsibilities: "Remind me to take lunch at 1 pm.", trigger_type: "daily", schedule_time: "13:00", next_run_at: soon, permissions: ["google:calendar:read"] }),
    crew("wellbeing", "Wind Down", { id: "wind", responsibilities: "When lunch is called, put the laptop to sleep.", trigger_type: "manual", permissions: ["action:windows.sleep"], configuration_plan: { upstream: ["lunch"], draft: { requested_actions: [{ operation: "windows.sleep" }] } } as never }),
    crew("research", "News Watch", { id: "news", responsibilities: "Tell me when something big happens in tech.", trigger_type: "interval", review_interval_minutes: 30, next_run_at: at(11), last_run_at: at(-19), permissions: ["feeds:read", "notifications:show"] }),
    crew("research", "Podcast Research", { id: "pod", responsibilities: "Find guests and topics for this week's episode from news feeds.", runtime_state: "working", permissions: ["feeds:read", "google:calendar:read"], configuration_plan: { goal: "Five guest ideas", run_until: "2026-11-30" } as never }),
    crew("files", "Episode Notes", { id: "notes", responsibilities: "Turn the research into show notes and draft the guest invite.", trigger_type: "manual", permissions: ["google:drive:read", "action:gmail.draft"], configuration_plan: { upstream: ["pod"], review: true, max_rounds: 3, draft: { requested_actions: [{ operation: "gmail.draft" }, { operation: "gmail.send" }] } } as never }),
    crew("operator", "Channel Lead", { id: "lead", responsibilities: "Run my YouTube channel: one good short video every day.", trigger_type: "daily", schedule_time: "10:00",
      runtime_state: "needs_input", question: "Today's video is ready: publish it as public, or keep it unlisted for a day?",
      configuration_plan: { leads_team: true, members: ["trend", "script"] } as never,
      held: { kind: "ask", from: "Channel Lead", at: at(-5), result: "Trend Researcher found 'laptop battery myths'. Script Writer made a 58-second script; I sent it back once to tighten the hook. It is good now." } } as never),
    crew("research", "Trend Researcher", { id: "trend", responsibilities: "Find what my audience is searching for this week.", trigger_type: "manual", configuration_plan: { lead: "lead" } as never, permissions: ["google:youtube:read"] }),
    crew("files", "Script Writer", { id: "script", responsibilities: "Write short, punchy video scripts.", trigger_type: "manual", configuration_plan: { lead: "lead" } as never, permissions: ["action:notes.write"] }),
    crew("operator", "YouTube Uploader", { id: "upl", responsibilities: "Upload the reviewed episode to YouTube.", trigger_type: "manual", runtime_state: "needs_input",
      question: "Episode Notes handed over work. Approve it for YouTube Uploader to start on, or send it back with a note.",
      configuration_plan: { upstream: ["notes"], approve_first: true } as never,
      held: { kind: "approve", from: "Episode Notes", at: at(-12), result: "Episode 12: three guests on local-first software. Title, description and chapters are ready.\n\nReviewed by Episode Notes: tight, on-topic, chapters match.", files: ["~/Videos/episode-12/final.mp4", "~/Videos/episode-12/thumbnail.png"] } } as never),
    crew("operator", "AIRouter Credits", { id: "credits", responsibilities: "Check my AIRouter balance daily and tell me when it is low.", trigger_type: "daily", schedule_time: "09:00", next_run_at: at(560), last_run_at: at(-880), permissions: ["notifications:show"], configuration_plan: { draft: { requested_actions: [{ operation: "browser.open", domains: ["airouter.io"] }] } } as never }),
    crew("computer", "PC Health", { id: "pc", responsibilities: "Watch battery drain and free up space when the disk is nearly full.", runtime_state: "needs_input", permissions: ["device:read", "device:clean_temp", "notifications:show"] }),
  ];
  const params = new URLSearchParams(location.search);
  // ?many=300: a big team, most of them using desktop alerts, some Gmail, a few a site of their own.
  const many = Number(params.get("many") || 0);
  if (many) {
    const kinds = ["communication", "research", "operator", "computer", "files", "schedule", "wellbeing"];
    crews.splice(0, crews.length, ...Array.from({ length: many }, (_, i) => crew(kinds[i % kinds.length], `Agent ${String(i + 1).padStart(3, "0")}`, {
      id: "m" + i, trigger_type: i % 5 ? "interval" : "gmail_message", next_run_at: at(5 + (i * 7) % 55), last_run_at: at(-25),
      permissions: [...(i % 4 ? ["notifications:show"] : []), ...(i % 6 === 0 ? ["google:gmail:read"] : []), ...(i % 9 === 0 ? ["action:windows.sleep"] : [])],
      configuration_plan: (i % 23 === 0 ? { draft: { requested_actions: [{ operation: "browser.open", domains: [`site${i}.example.com`] }] } } : {}) as never,
    })));
  }
  React.useLayoutEffect(() => {
    // Two of Mavo's models: the cloud one, and Ollama on this PC for the light agents.
    for (const c of crews) Object.assign(c, ["inbox", "lunch", "news", "urgent"].includes(c.id) ? { route_id: "local", provider: "ollama", model: "qwen2.5:3b" } : { route_id: c.route_id ?? "r" });
    Object.assign(crews.find(c => c.id === "inbox") ?? {}, { fallback: { from: "Ollama (qwen2.5:3b)", to: "AIRouter default (deepseek-v4-flash)", why: "The model's reply was not in the expected shape", at: at(-60) } });
    useAppStore.setState({ routes: [{ id: "r", name: "AIRouter default", provider: "airouter", model: "deepseek-v4-flash" }, { id: "local", name: "Ollama", provider: "ollama", model: "qwen2.5:3b" }] as never });
    useAppStore.setState({ crew: crews, setupDrafts: many ? [] : [crew("travel", "Trip Planner", { id: "trip", status: "draft", responsibilities: "Plan my Goa trip.", configuration_plan: { draft: { requested_actions: [{ operation: "browser.open", domains: ["irctc.co.in"] }] } } as never })],
      chatOpen: params.get("chat") !== "0", page: "home" });
  }, []);
  if (params.get("bare") === "1") return <div className="map-preview" style={{ width: 1200, height: 760, position: "relative" }}><AgentGraph crews={crews} drafts={[]} me="Asha" memory={[{ id: "1", text: "My mom is Sita", source: "Lunch Reminder", at: "" }]} selection={null} onSelect={() => undefined} onNew={() => undefined} /></div>;
  return <div className="map-preview" style={{ width: 1600, height: 940, position: "relative", overflow: "hidden" }}><Home /></div>;
}

/** The agent window as it opens on a click: a meeting crew working now, and a browser crew. */
function AgentWindow() {
  useAppStore.setState({ routes: [{ id: "r1", name: "Mavo Provider", provider: "cloud", model: "qwen3.7-flash" }] as never });
  const recipe = { final: "desk", steps: [{ id: "read_gmail", kind: "read", source: "gmail", new_only: true }, { id: "read_calendar", kind: "read", source: "calendar" }, { id: "desk", kind: "automation", automation: "agent.desk", uses: ["read_gmail", "read_calendar"], params: { start: "09:00", end: "18:00", days: ["mon", "tue", "wed", "thu", "fri"], duration_minutes: 30 } }] };
  const meeting = {
    id: "meet", name: "Meeting Reply Desk", template_id: "research", status: "active", is_running: true, runtime_state: "running", route_id: "r1", trigger_type: "gmail_message",
    responsibilities: "When someone emails to meet, check my calendar and book or offer times.", permissions: ["model:invoke", "google:gmail:read", "google:calendar:read"], agents: [],
    checkpoint: "Booked Fri 20 Nov, 10:00–10:45 AM with Aditya and confirmed by email.", max_model_calls: 20, daily_call_limit: 200,
    configuration_plan: { recipe, recipe_checked: true, composition: { agents: [{ key: "agent", actions: ["gmail.send", "calendar.create"] }] } },
    cycle: { run_id: "r", status: "running", started_at: new Date(Date.now() - 60000).toISOString(), steps: [{ title: "Your mail", status: "done" }, { title: "Your calendar", status: "done" }, { title: "Agent decides", status: "running" }], current: 2, done: 2, total: 3, question: null,
      thoughts: [{ label: "Aditya: Roadmap", text: "Reading it.", tool: "read" }, { label: "", text: "", tool: "find_free_times", outcome: "done", result: "Free: Fri 20 Nov, 10:00–10:45 AM" }, { label: "", text: "", tool: "calendar.create", outcome: "done", about: "Fri 20 Nov, 10:00–10:45 AM · Finalizing Project Roadmap" }] },
  } as unknown as CrewInstance;
  const browser = {
    id: "air", name: "AIRouter Credits", template_id: "operator", status: "active", is_running: true, runtime_state: "waiting", route_id: "r1", trigger_type: "interval", review_interval_minutes: 60,
    responsibilities: "Every hour, check my AIRouter credits on airouter.in.", permissions: ["model:invoke", "notifications:show"], agents: [], max_model_calls: 5, daily_call_limit: 48,
    checkpoint: "Credits left: $0.50\n- Last top-up: Nov 14 ($1.00)\n- $1 = ₹94.25", configuration_plan: {},
  } as unknown as CrewInstance;
  return <div style={{ display: "flex", gap: 32, alignItems: "flex-start" }}>
    {[meeting, browser].map(c => <div key={c.id} className="graph-panel" style={{ width: 460, position: "relative", padding: 16, background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8 }}><AgentPanel crew={c} onClose={() => undefined} /></div>)}
  </div>;
}

/** An agent just added, as its card shows in chat. */
function AddedView() {
  const draft = { name: "Priority Inbox Watch", responsibilities: "Every 30 minutes, read my new mail and alert me on my desktop about anything important: personal, work that needs action, security, billing, travel and time-sensitive mail. Skip promotions and newsletters.", template_id: "research", trigger_type: "interval", review_interval_minutes: 30, requested_google_capabilities: ["gmail:read"], requested_google_resources: ["gmail"], requested_actions: [], requested_notifications: true, requested_device_metrics: false, daily_call_limit: 48, max_model_calls: 5 };
  const crew = { id: "inbox", name: draft.name, status: "active", is_running: true, runtime_state: "waiting", template_id: "research", trigger_type: "interval", review_interval_minutes: 30, responsibilities: draft.responsibilities,
    permissions: ["model:invoke", "notifications:show", "google:gmail:read"], agents: [], hotkey: "Win+F9",
    configuration_plan: { phase: "ready", questions: [], missing: [], draft, first_run: { status: "passed", message: "" } } } as unknown as CrewInstance;
  return <div style={{ width: 760 }}><CrewSetupCard crew={crew} onRefine={() => undefined} /></div>;
}

/** Rooms: the list of agents and one agent's timeline. ?room=meet|air|mavo picks the room. */
function RoomsView() {
  useAppStore.setState({ routes: [{ id: "r1", name: "Mavo Provider", provider: "cloud", model: "qwen3.7-flash" }] as never });
  try { localStorage.setItem("mavo-room", query.get("room") ?? "meet"); } catch { /* preview */ }
  // Sample history for the rooms (no backend in the preview).
  const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();
  (api as unknown as Record<string, unknown>).crewRuns = async () => [];
  (api as unknown as Record<string, unknown>).googleStatus = async () => ({ signed_in: true, phase: "idle", expired: query.get("expired") === "1", capabilities: query.get("google") === "0" ? [] : ["gmail:read", "gmail:body"] });
  (api as unknown as Record<string, unknown>).crewAsks = async (id: string) => id === "air" ? [
    { id: "c1", kind: "run", question: "Check now", answer: String.raw`Credits left: 	extbf{\$0.50}`, pending: false, at: hoursAgo(1), task_id: null, delivered: ["desktop", "telegram"] },
    { id: "c2", kind: "run", question: "Check now", answer: "On it: checking now.", pending: true, at: hoursAgo(0), task_id: null },
  ] : id === "news" ? [
    { id: "a0", question: "Summarise my emails", answer: "\\section{Opportunities \\& Career}\n\\begin{itemize}\n\\item \\textbf{From:} Internshala\n\\textbf{Subject:} You are about to lose this opportunity | Confirm your spot\n\\textbf{Date:} 15 Nov 2026, 17:10 IST\n\\textit{Summary:} Urgent request to confirm a spot for an internship.\n\\textbf{Action:} \textbf{Urgent reply needed.}\n\\item \\textbf{From:} Team Unstop\n\\textbf{Subject:} You're Missing Out on an Exciting AWS Opportunity!\n\\textbf{Date:} 15 Nov 2026, 20:54 IST\n\\textit{Summary:} Alert about an AWS opportunity.\n\\textbf{Action:} Review needed.\n\\end{itemize}", pending: false, at: hoursAgo(1), task_id: "t0" },
    { id: "a2", kind: "beyond", question: "Email Ravi the summary every Friday", answer: "I can only read your inbox, so I can't send that email.", prompt: "Make an agent that emails Ravi my inbox summary every Friday at 5 PM.", pending: false, at: hoursAgo(0.5), task_id: null },
    { id: "a3", kind: "error", question: "What changed since yesterday?", answer: "Mavo could not answer that. Ask again.", pending: false, at: hoursAgo(0.4), task_id: null },
    { id: "a1", question: "Give me inbox summary", answer: "I'm reading your inbox now.", pending: true, at: hoursAgo(0), task_id: "t" }] : [];
  (api as unknown as Record<string, unknown>).crewTasks = async (id: string) => id === "air" ? [
    { id: "t3", title: "Credit check", status: "done", result: String.raw`Credits left: \textbf{\$0.50}` + "\n" + String.raw`\begin{itemize}\item Last top-up: Nov 14 (\$1.00)\end{itemize}`, error: null, used_calls: 4, budget_calls: 12, conversation_id: null, created_at: hoursAgo(1), finished_at: hoursAgo(0.98),
      steps: [{ id: "s", title: "Read the credits page", kind: "agent", status: "done", thinking: [{ label: "", text: "", tool: "browser.open", outcome: "done", about: "airouter.in/settings/credits", result: "Credits · AIRouter" }, { label: "", text: "", tool: "browser.read", outcome: "done", about: "Credits · AIRouter", result: "airouter.in/settings/credits" }] }] },
    { id: "t2", title: "Credit check", status: "failed", result: null, error: "It could not find the answer on the pages it read (airouter.in). It tries again at its next check.", used_calls: 3, budget_calls: 12, conversation_id: null, created_at: hoursAgo(2), finished_at: hoursAgo(1.97), steps: [] },
    { id: "t1", title: "Credit check", status: "done", result: String.raw`Credits left: \textbf{\$0.62}`, error: null, used_calls: 5, budget_calls: 12, conversation_id: null, created_at: hoursAgo(26), finished_at: hoursAgo(25.98), steps: [] },
  ] : [];
  const base = { template_id: "research", status: "active", is_running: true, runtime_state: "waiting", route_id: "r1", permissions: ["model:invoke"], agents: [], max_model_calls: 5, daily_call_limit: 48, daily_calls_used: 3, daily_triggers: [], configuration_plan: {} };
  const crews = [
    { ...base, id: "meet", name: "Meeting Desk", trigger_type: "gmail_message", responsibilities: "Book meetings people ask for.",
      checkpoint: "Aditya · Re: Roadmap\n- Booked Fri 20 Nov, 10:00–10:45 AM · Finalizing Project Roadmap\n- Replied: “Friday, November 20 from 10:00 AM works for me.”",
      asks: [{ id: "q1", question: "Ravi · Sync: Thursday 2 PM is busy and he offered nothing else. What should I do?", choices: ["Offer other times", "Decline politely"] }] },
    { ...base, id: "air", name: "AIRouter Credits", trigger_type: "interval", review_interval_minutes: 60, responsibilities: "Check my AIRouter credits.",
      cycle: query.get("room") === "air" ? { run_id: "x", status: "running", started_at: new Date().toISOString(), steps: [{ title: "Checking the site", status: "running" }, { title: "Writing it up", status: "waiting" }], current: 0, done: 0, total: 2, question: null, thoughts: [
        { label: "", text: "Opening airouter.in", tool: "action", aid: "a1", op: "browser.open", outcome: "done" },
        { label: "", text: "", tool: "browser.open", outcome: "done", about: "airouter.in/settings/credits", result: "Credits · AIRouter", aid: "a1" },
        { label: "", text: "Finding the credits page", tool: "action", aid: "a2", op: "browser.navigate", outcome: "done" },
        { label: "", text: "Reading your credits", tool: "action", aid: "a3", op: "browser.read", outcome: "running" },
      ] } : null, checkpoint: String.raw`Credits left: \textbf{\$0.50}
\begin{itemize}
\item Last top-up: Nov 14 (\$1.00)
\item Rate: \$1 = ₹94.25
\end{itemize}` },
    { ...base, id: "news", name: "Inbox Digest", trigger_type: "interval", review_interval_minutes: 30, responsibilities: "Summarise my inbox.", runtime_state: "waiting", cycle: { run_id: "r", status: "running", asked: "Give me inbox summary", started_at: new Date(Date.now() - 40000).toISOString(),
      steps: [{ title: "Read inbox", status: "done" }, { title: "Summarize priority inbox messages", status: "running" }, { title: "Send you the summary", status: "waiting" }], current: 1, done: 1, total: 3, question: null,
      thoughts: [{ label: "", text: "Reading your Gmail" }, { label: "", text: "Read 14 emails" }, { label: "", text: "Writing it up" }] } },
    { ...base, id: "inbox", name: "Priority Inbox Watch", trigger_type: "interval", review_interval_minutes: 30, responsibilities: "Read my new mail and alert me about anything important.", is_running: false, runtime_state: "needs_setup",
      last_runtime_error: "Allow gmail:read · Allow gmail:body", configuration_plan: { missing: ["Allow gmail:read", "Allow gmail:body", "Allow desktop updates"] } },
    { ...base, id: "pc", name: "PC Health", trigger_type: "interval", review_interval_minutes: 60, responsibilities: "Check disk space.", is_running: false, checkpoint: "Disk C: 41 GB free of 476 GB" },
  ] as unknown as CrewInstance[];
  return <PreviewWithCrews crews={crews} />;
}

/** The chat with its crews roaming behind it, Mavo thinking, and a long message being typed. */
function RealChat() {
  // A real chat, as the app got it (snapshots of the API, saved by a live test).
  const [turn, setTurn] = React.useState<{ reply: string } | null>(null);
  const [run, setRun] = React.useState<TaskRun | null>(null);
  React.useEffect(() => {
    void fetch("/snap/turn.json").then(r => r.json()).then(setTurn).catch(() => undefined);
    void fetch(`/snap/${query.get("run") ?? "task_done"}.json`).then(r => r.json()).then(setRun).catch(() => undefined);
  }, []);
  return <div className="chat-workspace" style={{ width: 860, minHeight: 760, border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
    <section className="chat-stage relative flex min-w-0 flex-1 flex-col">
      <div className="chat-message-scroll min-h-0 flex-1 px-8 py-8"><div className="mx-auto max-w-3xl chat-reading-column space-y-6">
        <div className="flex flex-col items-end gap-1"><div className="message-content message-user max-w-[80%] whitespace-pre-wrap text-[14px] leading-6">{query.get("say") ?? ""}</div></div>
        {turn && <div className="message-content message-assistant whitespace-pre-wrap text-[14px] leading-6 text-zinc-200">{turn.reply}</div>}
        {run && <TaskRunCard run={run} />}
      </div></div>
    </section>
  </div>;
}

function ChatLife() {
  const crews = ["mail", "meet", "news", "credits"].map((id, i) => ({ id, name: id, status: "active", is_running: i !== 3, runtime_state: i === 0 ? "running" : i === 1 ? "needs_input" : "waiting" } as CrewInstance));
  const empty = query.get("empty") === "1";
  const text = "Every morning at 8, read my unread mail from yesterday, pick out anything that needs a reply today, and draft short polite replies for me to check. Skip newsletters and anything from no-reply addresses, and tell me on my desktop when the drafts are ready.";
  const grow = (el: HTMLTextAreaElement | null) => { if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 260)}px`; } };
  return <div className="chat-workspace" style={{ width: 960, height: 660, border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
    <section className="chat-stage relative flex min-w-0 flex-1 flex-col" style={{ height: 660 }}>
      <AgentLife crews={crews} />
      <div className="chat-message-scroll min-h-0 flex-1 overflow-y-auto px-8 py-8"><div className="mx-auto max-w-3xl space-y-6">
        {empty ? <div className="chat-empty"><span className="chat-hello" aria-hidden="true"><AgentBot seed="mavo" state="ready" /></span><h2>What can I help with?</h2></div>
          : <><div className="flex flex-col items-end gap-1"><div className="message-content message-user max-w-[80%] whitespace-pre-wrap text-[14px] leading-6">Book a call with Ravi next week</div></div><Thinking /></>}
      </div></div>
      <form className="chat-composer px-8 pb-7" onSubmit={e => e.preventDefault()}><div className="mx-auto max-w-3xl"><div className="composer relative flex items-end gap-2 p-1.5">
        <div className="mention-field relative min-w-0 flex-1"><textarea ref={grow} rows={1} defaultValue={text} className="relative block min-h-9 w-full resize-none overflow-y-auto bg-transparent px-2 py-2 text-sm outline-none" /></div>
        <button className="composer-send" type="button">↑</button>
      </div></div></form>
    </section>
  </div>;
}

function Preview() {
  const show = (name: string) => (view === "all" && !["setup", "blender", "actions", "tasks"].includes(name)) || view === name;
  return <div className="app-shell" style={{ padding: 40, minHeight: "100vh", display: "grid", gap: 40, alignContent: "start" }}>
    {show("cards") && <Cards />}
    <div style={{ display: "flex", gap: 40, flexWrap: "wrap", alignItems: "flex-start" }}>
      {show("drawer") && <Drawer />}
      {show("desktop") && <Desktop />}
      {show("controls") && <Controls />}
      {show("setup") && <Setup />}
      {show("blender") && <Blender />}
      {show("actions") && <ActionsView />}
      {show("tasks") && <TaskCards />}
      {show("math") && <MathCard />}
      {show("build") && <BuildCards />}
      {show("missed") && <Missed />}
      {show("quick") && <QuickCrew />}
      {view === "trail" && <TrailView />}
      {view === "widget" && <Widget />}
      {view === "happened" && <Happened />}
      {view === "inbox" && <InboxView />}
      {show("swarm") && <><Swarm n={100} /><Swarm n={6} /></>}
      {show("mentions") && <Mentions />}
      {show("home") && <HomeView />}
      {view === "chat" && <ChatLife />}
      {view === "realchat" && <RealChat />}
      {view === "agent" && <AgentWindow />}
      {view === "rooms" && <RoomsView />}
      {view === "added" && <AddedView />}
      {view === "mailreport" && <MailReport />}
      {view === "graph" && <div className="bento-tile" style={{ width: 960, height: 300, overflow: "hidden", position: "relative" }}><Constellation compact crews={[
        { id: "a", name: "Placement Radar 2", permissions: ["action:browser.open"], responsibilities: "", status: "active", is_running: true, runtime_state: "idle", trigger_type: "interval" },
        { id: "b", name: "Temp Space Keeper", permissions: ["device:metrics"], responsibilities: "", status: "paused", is_running: false, runtime_state: "idle", trigger_type: "interval" },
      ] as unknown as CrewInstance[]} onOpen={() => undefined} /></div>}
      {view === "more" && <div className="surface" style={{ width: 560, padding: 20 }}><Report compact text={"Coverage\n\n" + Array.from({ length: 9 }, (_, i) => `- Page ${i + 1}: 20 rows captured`).join("\n")} /></div>}
      {view === "telegram" && <TelegramView />}
      {view === "orbs" && <OrbsView />}
      {view === "library" && <LibraryPage />}
      {view === "tgrow" && <TelegramRowView />}
      {view === "crown" && <CrownView />}
      {view === "orbtop" && <OrbTopView />}
      {view === "drive" && <DriveView />}
      {view === "teach" && <TeachView />}
      {view === "models" && <ModelsView />}
      {view === "sweep" && <Sweep />}
      {view === "live" && <div style={{ width: 460, display: "grid", gap: 16 }}>
        <LiveActions onStop={async () => undefined} cycle={{ run_id: "r", status: "running", started_at: new Date(Date.now() - 47000).toISOString(), done: 1, total: 2,
          steps: [{ id: "s1", title: "Reading your mail", status: "done" }, { id: "s2", title: "Adding to-dos", status: "running" }],
          thoughts: [
            { label: "", tool: "action", aid: "a0", op: "think", text: "Thinking it through", outcome: "done", thought: "Look for interview emails from the last 2 days, then add a to-do for each." , who: "Inbox Reader" },
            { label: "", tool: "action", aid: "a1", op: "gmail.search", text: "Looking for interview emails", outcome: "done", result: "3 emails", who: "Inbox Reader" },
            { label: "", tool: "action", aid: "a2", op: "gmail.read", text: "Reading the CRED email", outcome: "done", result: "Read it", why: "It asks for a time slot", who: "Inbox Reader" },
            { label: "", tool: "action", aid: "a3", op: "tasks.create", text: "Adding 'Pick a CRED interview slot' to your to-dos", outcome: "done", result: "Added", who: "Planner" },
            { label: "", tool: "action", aid: "a4", op: "calendar.create", text: "Booking Friday 4 PM for the interview", outcome: "failed", result: "You're busy then: Team sync 3:30-5 PM", who: "Planner" },
            { label: "", tool: "action", aid: "a5", op: "calendar.create", text: "Booking Friday 6 PM instead", outcome: "running", who: "Planner" },
          ] } as never} />
      </div>}
      {view === "log" && <div style={{ width: 460, display: "grid", gap: 16 }}>
        <RoomUpdate run={{ id: "a", at: new Date().toISOString(), report: 'windows.clean_temp {"older_than_days": 1, "empty_recycle_bin": false}\n→ deleted 27 files · freed 0.00 GB · skipped 1504 in use\ndevice.storage {"drive": "C:"}\n→ 18.89 GB free of 230.9 GB · 92% used\n→ alert: storage', error: null, cards: [], calls: 0, state: "done" } as never} />
        <RoomUpdate run={{ id: "b", at: new Date().toISOString(), report: 'gmail.search {"query": "newer_than:2d job"}\n→ 14 emails\ngmail.send {"to": "hr@cred.club", "subject": "Re: Assessment form"}\n→ waiting for your OK\nfinish\nTwo emails need you: the CRED form and YugaYatra asking for your resume.', error: null, cards: [], calls: 4, state: "done" } as never} />
      </div>}
      {view === "critique" && <div className="surface setup" style={{ width: 440 }}><CritiqueNote crewId="c1" onGoAhead={() => undefined} critique={{ verdict: "fix", covered: [], issues: ["It never says how much space it freed", "It runs every hour, not every 5 hours"], revised: true }} /></div>}
      {view === "celebrate" && <div className="surface setup" style={{ width: 680 }}><Celebration seed="inbox" name="Priority Inbox Watch" passed /></div>}
    </div>
  </div>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><Preview /></React.StrictMode>);

/** The window with these agents in it (the preview has no backend). */
function PreviewWithCrews({ crews }: { crews: CrewInstance[] }) {
  React.useState(() => { useAppStore.setState({ crew: crews, setupDrafts: [], page: "home" }); return 0; });
  return <div style={{ width: 1280, height: 780, border: "1px solid var(--border)" }}><Home /></div>;
}

/** The crown, as an alert arrives at the top middle of the screen: routine, then one that needs you. */
function CrownView() {
  const at = new Date(Date.now() - 60_000).toISOString();
  const base = { crew_id: "c", scheduled_for: at, local_date: at.slice(0, 10), kind: "crew_update" };
  const noop = () => undefined;
  return <div style={{ display: "grid", gap: 16 }}>
    {[{ ...base, id: "a", crew_name: "Priority Mail Alert", message: String.raw`\textbf{Priya} needs the signed internship offer letter back by Friday 5 pm.` },
      { ...base, id: "b", crew_name: "WhatsApp Quick Reply", kind: "approval", choices: ["Send", "Don't"], message: "Asha is waiting at the gate: send \"Coming down now!\"?" }]
      .map((r, i) => <div key={r.id} style={{ position: "relative", width: 560, height: 92 }}>
        <CrownAlert reminder={r} foldMs={i === 0 ? 8000 : null} foldKey={0} onOpen={noop} onDismiss={noop} onHold={noop} onRelease={noop} />
      </div>)}
  </div>;
}

/** Let me drive's card, at its one size (380×236): waiting for a page, then on one. */
function DriveView() {
  const noop = () => undefined;
  const page = { url: "https://airouter.in/dashboard", title: "AirRouter · Credits" };
  const cards = [
    <DriveBot driving={{ crew_id: "a", name: "AirRouter Credit Watch", page }} onDone={noop} />,
    <DriveBot driving={{ crew_id: "b", name: "AirRouter Credit Watch", page, recording: true, steps: 3, reads: 1, recent: ["Click “Dashboard”", "Read this page: Usage", "Click “Credits”"] }} onDone={noop} />,
    <DriveBot driving={{ crew_id: "c", name: "AirRouter Credit Watch", page }} onDone={noop} initial={{ steps: ["Open airouter.in", "Click “Dashboard”", "Click “Credits”", "Read this page: AirRouter · Credits"], needs: ["browser.click"] }} />,
  ];
  return <div style={{ display: "flex", gap: 16 }}>
    {cards.map((card, i) => <div key={i} style={{ width: 380, height: 320 }}><div className="drive-stage" style={{ height: "100%" }}>{card}</div></div>)}
  </div>;
}

/** Setup for a browsing agent: exploring for up to 3 minutes, then, if it could not find its way,
 *  the offer to show it once. */
function TeachView() {
  const started = new Date(Date.now() - 128_000).toISOString();
  return <div className="surface setup" style={{ width: 640, display: "grid", gap: 18 }}>
    <TestProgress run={{ status: "running", message: "", started_at: started, limit_seconds: 180, explore: true, live: { steps: [{ title: "Open airouter.in", status: "done" }, { title: "Find the credit balance", status: "running" }], now: "Looking through the dashboard", second: false, at: started } }} />
    <TeachIt crewId="c" job="Check airouter.in credits" message="It explored the site for 3 minutes without finding its page." onTestAgain={() => undefined} />
  </div>;
}

/** The icon at the top middle, pointed at: its menu dropping down from it. */
function OrbTopView() {
  React.useEffect(() => { document.documentElement.dataset.dock = "top-center"; document.documentElement.classList.add("overlay-root"); }, []);
  const noop = () => undefined;
  return <div style={{ width: 248, height: 336, position: "relative" }}>
    <div className="orb-menu-stage">
      <OrbMenu headline="3 running" tone="good" running={3} missed={2} pending={1} needs={[{ id: "w", name: "WhatsApp Quick Reply", reason: "A reply waits for your OK" }]}
        muted={false} confirmQuit={false} onOpen={noop} onNew={noop} onAgents={noop} onMissed={noop} onAttention={noop} onNeed={noop} onMute={noop} onUnmute={noop} onAskQuit={noop} onQuit={noop} />
      <div className="orb-foot"><span /><div className="orb-slot"><button className="status-orb" data-state="good"><MavoMark className="orb-mark" /><span className="orb-dot" /></button></div></div>
    </div>
  </div>;
}

/** The Models map: Mavo Core as the hub, the thread to the agents (?own=1: their own model). */
function ModelsView() {
  const own = query.get("own") === "1";
  React.useState(() => {
    const route = (id: string, name: string, model: string) => ({ id, name, model, provider: "airouter", has_credential: true }) as unknown as ModelRoute;
    useAppStore.setState({ routes: [route("core", "AIRouter", "claude-sonnet-4.5"), route("cheap", "AIRouter", "deepseek-v4-flash")] });
    const a = api as unknown as Record<string, unknown>;
    a.routes = async () => useAppStore.getState().routes;
    a.planningRoute = async () => ({ route_id: "core" });
    a.agentsModel = async () => ({ route_id: own ? "cheap" : null });
    return 0;
  });
  if (query.get("ob") === "1") return <div className="onboarding" style={{ width: 1280, display: "grid", gridTemplateColumns: "260px 1fr" }}><section className="ob-stage"><div className="ob-column">
    <p className="ob-eyebrow">Step 1 of 4</p><h1>Choose your models</h1><p className="ob-line">Mavo Core plans; your agents do the daily jobs.</p><div className="ob-body"><ModelRoles /></div></div></section></div>;
  return <div style={{ width: 900 }}><ModelRoles /></div>;
}
