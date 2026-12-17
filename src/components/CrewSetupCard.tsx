import { TypedText } from "./TypedText";
import { crewKind, kindLabel } from "../lib/runKind";
import { actionName, plainText } from "../lib/plainWords";
import { ArrowUpRight, Bell, Check, ChevronDown, Clock, Globe, Keyboard, LoaderCircle, Send, Users } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode, type CSSProperties } from "react";
import { CrewMembers, crewComposition } from './CrewMembers';
import { TeachIt } from './TeachIt';
import { firstRunLine, firstRunResult, levelName, setupBlockers, type FirstRunResult } from '../lib/firstRun';
import {CrewChangePreview} from './CrewChangePreview';
import { Understood } from './Understood';
import { Report } from './Report';
import { WorkflowFlow, runPath, type FlowStep } from './WorkflowFlow';
import { AgentBot } from './AgentBot';
import { CrewAvatar } from './CrewAvatar';
import { agentStyle } from './CrewFan';
import { DeskSettingsLine, type DeskParams } from './DeskSettingsLine';
import {FirstRunReads} from './FirstRunReads';
import type { TelegramStatus } from "../types";
import type { CrewInstance, GoogleCapability } from "../types";
import { api, ApiError } from "../lib/api";
import { useGoogleConnection } from "../lib/useGoogleConnection";
import { RUN_TOOLS } from "../lib/actionRuleInput";
import { useAppStore } from "../store/app";
import { ActionAccessEditor, emptyRule, type ActionRule } from "./ActionAccessEditor";
import { PermissionPicker, permissionLabels } from "./PermissionPicker";
import { DeleteCrewDialog } from "./DeleteCrewDialog";
import { SignedInLine } from "./SignedInLine";
import { ConnectorPermissions } from "./ConnectorAccounts";
import { SaveLoginForm } from "./SaveLogin";
import { SignInLink } from "./SiteLine";
import { endLine, triggerLine } from "./CrewCard";
import { groupedAccess, plainAccess, plainAccessText } from '../lib/plainAccess';
import { plainError } from '../lib/shownText';
import { RepeatLine, TestProgress } from './TestProgress';
import { AgentFlow } from './AgentFlow';

// Reading and finding things is allowed with one switch; doing things (click, type) is its own switch.
const SAFE_OPERATIONS = ["browser.open", "browser.read", "browser.search", "browser.navigate", "browser.scroll", "browser.wait"];
const ACTING_OPERATIONS = ["browser.click", "browser.double_click", "browser.drag", "browser.hover", "browser.fill", "browser.upload", "browser.select", "browser.press"];
// Making files and running scripts in a project folder. Allowing it is one switch because every
// script run still waits for the person's own OK (and the files stay inside the project).
const PROJECT_OPERATIONS = ["project.create", "project.write", "project.read", "project.run"];
const ACTION_FIELDS = ["domains", "folders", "apps", "recipients", "repositories"] as const;

type Requested = { operation: string; domains?: string[]; folders?: string[]; apps?: string[]; recipients?: string[]; repositories?: string[]; ask?: boolean | null };

const unique = (values: string[]) => [...new Set(values)];
// Running a script with limits needs its tools named; when the chat did not, offer the two that exist.
const appsOf = (a: Requested) => a.apps?.length ? a.apps : a.operation === "project.run" ? RUN_TOOLS : [];

/** A real site's address: "*" (any site) is not one to sign in to, and "*.naukri.com" is naukri.com. */
function siteOf(domain: string): string | null {
  const host = domain.trim().toLowerCase().replace(/^\*\./, "").replace(/^www\./, "");
  return /^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$/.test(host) ? host : null;
}

export function sitesOf(text: string, actions: Requested[]): string[] {
  const fromActions = actions.filter(a => a.operation.startsWith("browser.")).flatMap(a => a.domains ?? []);
  // Named in its job too ("search linkedin.com and naukri.com"), with or without https://.
  const named = [...text.matchAll(/(?:https?:\/\/)?((?:[a-z0-9-]+\.)+(?:com|in|io|org|net|co|dev|ai|jobs|careers)\b)/gi)].map(m => m[1]);
  const all = unique([...fromActions, ...named].map(siteOf).filter((d): d is string => !!d))
    .filter(d => d !== "html.duckduckgo.com" && !/\.(pdf|docx?|txt|csv|md)$/i.test(d));
  // placements.example.com and example.com are one site to the person: keep the specific one.
  return all.filter(d => !all.some(other => other !== d && other.endsWith("." + d))).slice(0, 3);
}

function siteGuess(text: string, actions: Requested[]): string {
  return sitesOf(text, actions)[0] ?? "";
}

function describeSafe(actions: Requested[]): string {
  const domains = actions.flatMap(a => a.domains ?? []);
  const sites = unique(domains.map(siteOf).filter((d): d is string => !!d)).filter(d => d !== "html.duckduckgo.com");
  const searches = actions.some(a => a.operation === "browser.search");
  const where = sites.length ? " " + sites.join(", ") : domains.includes("*") ? " any site" : "";
  return (searches ? "Search the web" : "Open and read") + where;
}

/** What "Tell me on my desktop" will actually do, said plainly: alerts at once, gathered into
 *  Mavo's summary, or none. "New results show on the Mavo icon" hid that a routine report could
 *  wait half an hour, and a News Pulse run showed no alert when it finished. */
export function alertHint(on: boolean, delivery: "now" | "summary"): string {
  if (!on) return "Off: its results stay in Mavo and nothing pops up.";
  return delivery === "now"
    ? "Each new result pops up on your desktop as soon as it is ready."
    : "Its results wait for Mavo's summary, which gathers routine updates (every 30 minutes by default). Questions and problems still come at once.";
}

export function Switch({ on, onChange, disabled }: { on: boolean; onChange: (value: boolean) => void; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={on} disabled={disabled} className="resource-switch" onClick={() => onChange(!on)}><span /></button>;
}

export function Row({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return <div className="list-row"><div className="min-w-0 flex-1"><p className="text-[14px] text-zinc-50">{title}</p>{hint && <p className="mt-0.5 text-[12px] text-zinc-500">{hint}</p>}</div>{children}</div>;
}

const celebrated = new Set<string>();

// A test seen running, then passed: celebrated once, for a few seconds. Kept outside the card
// because the card is rebuilt whenever its plan changes (and would forget it had seen it run).
const lastStatus = new Map<string, string>();
const appeared = new Set<string>();
const celebrateUntil = new Map<string, number>();
const CELEBRATE_MS = 6500;

/** The moment it works: a tick drawn in a ring, a soft burst of dots once, its bot hopping, and
 *  one line saying it is on. Plays once; still for reduced motion. */
export function Celebration({ seed, name, passed, crew }: { seed: string; name: string; passed: boolean; crew?: CrewInstance }) {
  return <div className="celebrate" role="status">
    <div className="celebrate-art" aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => <i key={i} className="celebrate-dot" style={{ ["--a" as string]: `${i * 36}deg`, ["--d" as string]: `${(i % 3) * 60}ms` }} />)}
      <svg className="celebrate-check" width="44" height="44" viewBox="0 0 44 44" fill="none">
        <circle className="celebrate-ring" cx="22" cy="22" r="19" />
        <path className="celebrate-tick" d="M13.5 22.5l6 6 11-12" />
      </svg>
      <span className="celebrate-bot">{crew ? <CrewAvatar crew={crew} state="ready" /> : <AgentBot seed={seed} state="ready" />}</span>
    </div>
    <div className="celebrate-words">
      <b>{passed ? "It works" : "It's on"}</b>
      <span>{`${name} works on its own from now. You'll hear from it when something matters.`}</span>
    </div>
  </div>;
}

const WRITES = /:(send|modify|write)$/;

/** The Google access an action needs: what allowing it grants. */
function capabilityOf(operation: string): string | null {
  const [service, verb] = operation.split('.');
  if (service === 'gmail') return verb === 'send' ? 'gmail:send' : 'gmail:modify';
  if (['calendar', 'tasks', 'drive', 'contacts'].includes(service)) return `${service}:write`;
  return null;
}

/** Settings shown in full, or folded under one line when they are one easy step. */
function FoldIf({ fold, label, children }: { fold: boolean; label: string; children: ReactNode }) {
  return fold ? <details className="setup-more"><summary>{label}</summary><div className="mt-3 space-y-4">{children}</div></details> : <>{children}</>;
}

type TestLevel = 'quick' | 'standard' | 'thorough';
const SERVICE_NAMES: Record<string, string> = { gmail: "Gmail", calendar: "Calendar", tasks: "Tasks", drive: "Drive", contacts: "Contacts", youtube: "YouTube" };

/** The Google reads a draft asks for (its capabilities, and each resource's read). */
function draftReads(draft: { requested_google_capabilities: string[]; requested_google_resources: string[] }): GoogleCapability[] {
  return unique([...draft.requested_google_capabilities, ...draft.requested_google_resources.map(r => `${r}:read`)]).filter(c => !WRITES.test(c)) as GoogleCapability[];
}

/** "on airouter.in", "to ravi@…": the limits an action was asked with, in a few words. */
/** Where an action may act, one switch each: "On github.com", "To meera@…", "In Projects". */
const LIMIT_FIELDS: ["domains" | "apps" | "recipients" | "folders", (value: string) => string][] = [
  ["domains", v => "On " + v], ["apps", v => "Uses " + v], ["recipients", v => "To " + v], ["folders", v => "In " + v],
];
/** An action that must say where it acts, asked with nothing listed: one switch for "anywhere"
 *  (Mavo's own checks still apply). Without it the card had nothing to switch, and Turn it on
 *  failed with "add the email addresses in Action rules". */
export function openLimit(operation: string): ["recipients" | "domains", string] | null {
  if (operation === "gmail.send" || operation === "gmail.draft") return ["recipients", "To anyone"];
  if (operation.startsWith("browser.")) return ["domains", "On any site"];
  return null;
}
function limitOpen(a: { operation: string; domains?: string[]; recipients?: string[] }, rule: { mode?: string; domains?: string[]; recipients?: string[] } | undefined): boolean {
  const open = openLimit(a.operation);
  return !!open && !(a[open[0]] ?? []).length && !(rule?.[open[0]] ?? []).length && rule?.mode !== "unrestricted";
}

function limitsOf(a: { domains?: string[]; folders?: string[]; recipients?: string[] }): string {
  const parts = [a.domains?.length ? `on ${a.domains.join(", ")}` : "", a.recipients?.length ? `to ${a.recipients.join(", ")}` : "", a.folders?.length ? `in ${a.folders.join(", ")}` : ""].filter(Boolean);
  return parts.length ? ` · ${parts.join(" · ")}` : "";
}

/** Everything a new agent will be allowed, in full, before it is added: what Mavo decided it
 *  needs. Switched off below, an item shows as off. */
/** While it is tested: what Mavo is doing, and why an agent is tested at all. Lines arrive one
 *  after another, typed, over a quiet moving scan. */
/** What Mavo's critic checked before this design was shown: each thing asked for, done, and
 *  what it could not put right (it already had the design fixed once when it could). */
export function CritiqueNote({ critique, crewId, onGoAhead }: { critique: { verdict: "pass" | "fix"; covered: string[]; issues: string[]; revised: boolean }; crewId?: string;
  /** The person goes on with the design as it is, though the critic disagreed: its access shows. */
  onGoAhead?: () => void }) {
  // One quiet line when it passed; what it found is shown at once when it did not, since the
  // person decides on it: fix it, or go ahead anyway.
  const [open, setOpen] = useState(critique.verdict === "fix");
  const [wentOn, setWentOn] = useState(false);
  // "Fix it": the critic's own notes go back to Mavo for this design, as if the person typed
  // them, so they never have to put a problem they did not find into words.
  const [asked, setAsked] = useState(false);
  const fix = () => {
    const store = useAppStore.getState();
    const chat = store.conversations.find(c => c.id === store.activeConversationId) ?? null;
    if (!chat || !crewId || asked) return;
    setAsked(true);
    const message = "Please fix this: " + critique.issues.join("; ") + ".";
    void import("../lib/chatController").then(m => m.sendCoreMessage(chat, message, crewId));
  };
  const canFix = critique.verdict === "fix" && critique.issues.length > 0 && !!crewId;
  const head = critique.verdict === "pass"
    ? critique.revised ? "Checked and fixed by Mavo" : "Checked by Mavo"
    : "Not quite right yet";
  return <div className="critique" data-verdict={critique.verdict}>
    <button type="button" className="critique-head" aria-expanded={open} onClick={() => setOpen(o => !o)}>
      <span className="critique-mark" aria-hidden="true">{critique.verdict === "pass" ? <Check size={12} strokeWidth={3} /> : "!"}</span>
      <b>{head}</b>
      <ChevronDown size={15} className="critique-chevron" aria-hidden="true" />
    </button>
    <AnimatePresence initial={false}>{open && <motion.div key="body" className="critique-body"
      initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
      transition={{ duration: .3, ease: [.16, 1, .3, 1] }} style={{ overflow: "hidden" }}>
      {critique.verdict === "pass" && critique.covered.length > 0 && <ul className="critique-ok">{critique.covered.map((c, i) => <li key={i} style={{ ["--i" as string]: i } as CSSProperties}><Check size={12} aria-hidden="true" />{c}</li>)}</ul>}
      {critique.issues.length > 0 && <ul className="critique-bad">{critique.issues.map((c, i) => <li key={i}>{c}</li>)}</ul>}
      {critique.issues.length > 0 && !canFix && <p className="critique-hint">Tell Mavo in the chat what to change.</p>}
    </motion.div>}</AnimatePresence>
    {/* Under what it found: the person reads it, then fixes it or goes ahead. */}
    {(canFix || (critique.verdict === "fix" && onGoAhead && !wentOn)) && <div className="critique-actions">
      {canFix && <button type="button" className="btn-primary critique-fix" disabled={asked} onClick={fix}>{asked ? "Fixing…" : "Fix it"}</button>}
      {critique.verdict === "fix" && onGoAhead && !asked && !wentOn && <button type="button" className="btn-secondary critique-anyway" onClick={() => { setWentOn(true); onGoAhead(); }}>Go ahead anyway</button>}
    </div>}
  </div>;
}

export function TestingNote({ sample, run }: { sample: boolean; run?: FirstRunResult }) {
  const lines = [
    sample
      ? "Mavo wrote a few made-up emails for this, so nothing real is read, sent or changed."
      : "It works on your real data, but nothing is sent or changed while it is tested.",
    "An agent is software: it cannot be held accountable for a mistake. So Mavo watches what it does on these before it does anything for you.",
    "If it gets something wrong, you see it here first, and nothing happens.",
  ];
  const [shown, setShown] = useState(1);
  useEffect(() => {
    if (shown >= lines.length) return;
    const t = window.setTimeout(() => setShown(n => n + 1), 1800);
    return () => window.clearTimeout(t);
  }, [shown, lines.length]);
  return <div className="testing-note" role="status" aria-live="polite">
    <div className="testing-head"><span className="testing-scan" aria-hidden="true"><i /></span><b>Testing how it behaves</b>{levelName(run) && <span className="test-mode" title="The test you chose">{levelName(run)}</span>}</div>
    {run && run.kind !== 'workflow' && <TestProgress run={run} />}
    {lines.slice(0, shown).map((line, n) => <p key={n}><TypedText text={line} animate /></p>)}
  </div>;
}

/** What an agent asks to do, one line each; a switch on each turns it on or off before it is
 *  added (a line without a switch follows another, as Telegram follows desktop alerts). */
export type ChangeChoice = "ask" | "allow" | "off";
type NeedItem = { key: string; text: string; on: boolean; sub?: boolean; onChange?: (on: boolean) => void;
  /** A change (sending, deleting, running): answered with buttons, never a switch left on. */
  choice?: { value: ChangeChoice | null; onChange: (value: ChangeChoice) => void; alwaysAsks?: boolean } };

/** Ask me each time / Allow / Don't allow, side by side: nothing is chosen for the person. */
/** The changes Mavo Core marked to ask about first: what the person said ("ask me before
 *  deleting"), or asking when they did not say. A draft starts these on "Ask me each time", the
 *  safe answer, so the card and its buttons agree; Allow is only ever the person's own press. */
export function askedFirst(policies: { operation: string; read_only?: boolean | null }[], requested: { operation: string; ask?: boolean | null }[]): string[] {
  return policies.filter(a => a.read_only === false && requested.some(r => r.operation === a.operation && r.ask === true)).map(a => a.operation);
}

export function ChangeButtons({ value, onChange, alwaysAsks = false, label }: { value: ChangeChoice | null; onChange: (value: ChangeChoice) => void; alwaysAsks?: boolean; label: string }) {
  const options: [ChangeChoice, string, string][] = [["ask", "Ask", "Ask me each time"], ["allow", "Allow", "Go ahead without asking"], ["off", "Off", "Never"]];
  return <div className="change-choice" role="radiogroup" aria-label={label}>
    {options.filter(([id]) => !(alwaysAsks && id === "allow")).map(([id, words, meaning]) => <button key={id} type="button" role="radio" title={meaning} aria-label={meaning} aria-checked={value === id} data-on={value === id || undefined} data-choice={id} onClick={() => onChange(id)}>{words}</button>)}
  </div>;
}

/** What an agent asks to do, one line each: a switch for what it reads, three buttons for what
 *  it changes (a line without either follows another, as Telegram follows desktop alerts). */
export function NeedsList({ items, required = false }: { items: NeedItem[]; required?: boolean }) {
  if (!items.length) return null;
  return <div className="needs-list"><p className="needs-list-head">{required ? "Access" : "Access for this agent"}</p>
    <ul>{items.map((i, n) => <li key={i.key} data-off={(i.choice ? i.choice.value !== "ask" && i.choice.value !== "allow" : !i.on) || undefined} data-sub={i.sub || undefined} data-change={i.choice ? true : undefined} data-pending={i.choice && i.choice.value === null ? true : undefined} style={{ ["--i" as string]: n } as CSSProperties}>
      <span>{i.text}</span>
      {i.choice ? <ChangeButtons value={i.choice.value} onChange={i.choice.onChange} alwaysAsks={i.choice.alwaysAsks} label={i.text} />
        : i.onChange ? <Switch on={i.on} onChange={i.onChange} /> : <em>{i.on ? "with alerts" : "off"}</em>}
    </li>)}</ul></div>;
}

/** "Send to Telegram": this agent's alerts on the person's phone too. Saved at once. Needs its
 *  alerts on; offers setup when Telegram is not linked yet. */
export function TelegramRow({ crew, alerts, initial }: { crew: CrewInstance; alerts: boolean; initial?: TelegramStatus | null }) {
  const [status, setStatus] = useState<TelegramStatus | null | undefined>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (status === undefined) void api.telegram().then(setStatus).catch(() => setStatus(null)); }, [status]);
  const saved = !!crew.configuration_plan?.draft?.requested_telegram;
  // It moves when pressed; it goes back only if saving fails, saying why.
  const [shown, setShown] = useState<boolean | null>(null);
  const on = shown ?? saved;
  useEffect(() => { setShown(null); }, [saved]);
  async function change(next: boolean) {
    setBusy(true); setError(null); setShown(next);
    try { useAppStore.getState().upsertCrew(await api.crewTelegram(crew.id, next)); }
    catch (e) {
      setShown(null);
      const why = e instanceof Error ? e.message : "";
      // "Not Found" is an older Mavo running behind this screen; "Crew not found", a removed agent.
      setError(why === "Not Found" ? "Restart Mavo to use this switch." : /crew not found/i.test(why) ? "This agent was removed." : why || "Could not change it.");
    }
    finally { setBusy(false); }
  }
  const linked = !!status?.linked;
  const hint = !alerts ? "Turn on desktop alerts first: Telegram gets the same ones."
    : !linked ? "Your Telegram is not linked yet."
    : status?.alerts ? "All your alerts already go there; this keeps it on if you change that."
    : "Its alerts go to your Telegram too.";
  return <Row title="Send to Telegram" hint={hint}>
    <div className="flex items-center gap-2">
      {!linked && status !== undefined && <button type="button" className="btn-quiet !py-1" onClick={() => useAppStore.getState().setPage("resources")}>Set up</button>}
      <Switch on={on && alerts} onChange={v => void change(v)} disabled={busy || !alerts} />
    </div>
    {error && <p className="na-error" role="alert">{error}</p>}
  </Row>;
}

export function CrewSetupCard({ crew, onRefine }: { crew: CrewInstance; onRefine?: (id: string) => void }) {
  const plan = crew.configuration_plan?.draft ? crew.configuration_plan : null;
  const awaitingAnswers = !!plan?.questions?.length || plan?.phase === "needs_input";
  const routes = useAppStore(s => s.routes);
  const draftMode = crew.status === "draft";
  const composition = crewComposition(crew);
  const adaptive = crew.trigger_type !== 'daily' && crew.template_id !== 'computer' && !!composition?.agents.length &&
    (draftMode || composition.agents.some(agent => agent.planning_mode === 'adaptive'));

  // Mavo decided what a new agent needs: all of it is listed first on the card ("What it needs"),
  // off until the person switches it on, and the agent cannot be turned on until each is.
  const grantedReads = crew.permissions.filter(p => p.startsWith("google:")).map(p => p.slice(7)) as GoogleCapability[];
  const askedReads = draftMode && plan ? draftReads(plan.draft) : [];
  const [caps, setCaps] = useState<GoogleCapability[]>(() => grantedReads);
  const [connectorCaps, setConnectorCaps] = useState<string[]>(() => draftMode && plan?.draft.requested_connector_capabilities?.length
    ? unique([...crew.permissions.filter(p => p.startsWith("github:") || p.startsWith("feeds:")), ...plan.draft.requested_connector_capabilities])
    : crew.permissions.filter(p => p.startsWith("github:") || p.startsWith("feeds:")));
  const [actions, setActions] = useState<Record<string, ActionRule>>({});
  const [savedOperations, setSavedOperations] = useState<string[]>([]);
  // What the draft asks for is what the person asked for in chat, so it starts on.
  const [notifications, setNotifications] = useState(draftMode ? !!plan?.draft.requested_notifications : crew.permissions.includes("notifications:show"));
  // When its desktop alerts come: as soon as a result is ready, or gathered into Mavo's summary.
  // A Crew without its own choice follows Mavo's rule, shown here as what it does: reports from
  // one that repeats on a timer wait for the summary; anything else comes at once. A new Crew
  // starts on "right away": turning alerts on means wanting to hear when it runs.
  const savedDelivery = (crew.configuration_plan as { delivery?: string } | null | undefined)?.delivery;
  const [delivery, setDelivery] = useState<"now" | "summary">(
    savedDelivery === "now" || savedDelivery === "summary" ? savedDelivery
      : draftMode ? "now"
      : crew.trigger_type === "interval" && !crew.schedule_time ? "summary" : "now");
  const [device, setDevice] = useState(draftMode ? !!plan?.draft.requested_device_metrics : crew.permissions.includes("device:read"));
  const [weather, setWeather] = useState(draftMode ? !!plan?.draft.requested_weather : crew.permissions.includes("weather:read"));
  // Freeing space deletes files: the person chooses, with buttons, whether each run asks them,
  // goes ahead or never deletes. Nothing is chosen for a draft (it once started on, and an agent
  // deleted 15 GB without a word).
  const cleanup = plan?.draft.device_monitor?.clean_temp_days ? plan.draft.device_monitor : null;
  const cleanupWords = cleanup ? `Delete your temp files older than ${cleanup.clean_temp_days === 1 ? "a day" : `${cleanup.clean_temp_days} days`}${cleanup.empty_recycle_bin ? " and empty the Recycle Bin (permanent)" : ""}` : "";
  const [cleanChoice, setCleanChoice] = useState<ChangeChoice | null>(draftMode ? null : crew.permissions.includes("device:clean_temp") ? (plan?.cleanup_ask ? "ask" : "allow") : "off");
  const clean = cleanChoice === "ask" || cleanChoice === "allow";
  const chooseClean = (value: ChangeChoice) => { touched.current = true; setCleanChoice(value); };
  // A draft's changes start unanswered: each one is chosen with its buttons before it is added.
  const [chosen, setChosen] = useState<Record<string, true>>({});
  // Access shows once the critic agreed, or the person chose to go ahead with what it found
  // (a new critique after "Fix it" is decided afresh).
  const [wentAhead, setWentAhead] = useState<string | null>(null);
  // Each agent names its own model; the crew's main one is picked for it when saved.
  const route = crew.route_id ?? "";
  const touched = useRef(false);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  // A complete draft still needs its access and test/add controls visible. "Ready" is
  // configuration state, not proof that the user has activated this Crew.
  const [editing, setEditing] = useState(draftMode || plan?.phase !== "ready");
  const [loading, setLoading] = useState(!!plan?.draft.requested_actions.length);
  const [policyError,setPolicyError]=useState(false);
  const [confirmable,setConfirmable]=useState<string[]>([]);
  const [mandatory,setMandatory]=useState<string[]>([]);
  const [policyRetry,setPolicyRetry]=useState(0);
  const [error, setError] = useState<string | null>(null);
  const google = useGoogleConnection(!awaitingAnswers);
  const fresh = celebrated.has(crew.id) && crew.status !== "draft";
  // Its parts rise in one after another the first time it appears, not on every update after.
  const [entering] = useState(() => { const first = !appeared.has(crew.id); appeared.add(crew.id); return first; });
  // Seen running, now passed: the moment to celebrate.
  const status = (plan as { first_run?: { status?: string } } | undefined)?.first_run?.status ?? "";
  if (lastStatus.get(crew.id) === "running" && status === "passed") celebrateUntil.set(crew.id, Date.now() + CELEBRATE_MS);
  lastStatus.set(crew.id, status);
  const [, redraw] = useState(0);
  const celebrating = (celebrateUntil.get(crew.id) ?? 0) > Date.now();
  useEffect(() => { if (!celebrating) return; const t = window.setTimeout(() => redraw(n => n + 1), (celebrateUntil.get(crew.id) ?? 0) - Date.now() + 50); return () => window.clearTimeout(t); }, [celebrating, crew.id]);

  useEffect(() => { if (!fresh) return; const t = window.setTimeout(() => celebrated.delete(crew.id), 4500); return () => window.clearTimeout(t); }, [fresh, crew.id]);

  useEffect(() => {
    if (awaitingAnswers || !plan?.draft.requested_actions.length) return;
    let active = true;
    void api.actionPolicies(crew.id, true).then(v => {
      if (!active) return;
      const relevant = v.actions.filter(a => plan.draft.requested_actions.some(r => r.operation === a.operation));
      setConfirmable(relevant.filter(a=>a.read_only===false&&a.confirmation!=='mandatory').map(a=>a.operation));
      setMandatory(relevant.filter(a=>a.confirmation==='mandatory').map(a=>a.operation));
      // A draft's actions start off, even one copied from Mavo Core's own settings (Send email
      // on for Core turned it on for every new agent): the person switches each one on.
      const fresh = crew.status === "draft";
      setSavedOperations(fresh ? [] : relevant.filter(a => a.rule.enabled).map(a => a.operation));
      setActions(Object.fromEntries(relevant.map(a => {
        const requested = plan.draft.requested_actions.find(r => r.operation === a.operation)!;
        const rule = { ...a.rule, ...(fresh ? { enabled: false } : {}) };
        if (!rule.enabled) { for (const field of ACTION_FIELDS) if (!rule[field]?.length) rule[field] = requested[field] ?? []; rule.ask = requested.ask ?? false; }
        // Still a draft: Mavo Core's latest choice ("go out automatically") wins over a rule saved
        // for an earlier version of it; the person's switch decides from here.
        else if (crew.status === "draft" && requested.ask != null) rule.ask = requested.ask;
        // Marked to ask first: it starts on "Ask me each time", already answered (askedFirst).
        if (fresh && askedFirst([a], [requested]).length) { rule.enabled = true; rule.ask = true; rule.mode = "restricted"; }
        return [a.operation, rule];
      })));
      if (fresh) setChosen(Object.fromEntries(askedFirst(relevant, plan.draft.requested_actions).map(op => [op, true as const])));
      setLoading(false);
      setPolicyError(false);
    }).catch(e => { if (active) {setLoading(false);setPolicyError(true);setError(e instanceof Error?e.message:'Could not load action access.');} });
    return () => { active = false; };
  }, [crew.id, awaitingAnswers,policyRetry]);


  // What a new draft needs starts off: the person switches on each thing it asked for, and
  // it cannot be turned on until they have (missingNeeds).

  // A draft that sends, books or writes gets its whole path written as soon as it is shown:
  // the person sees every case it handles before testing it.
  const paths = (plan ?? {}) as { recipe?: { steps?: FlowStep[]; final?: string }; workflow_draft?: { steps?: FlowStep[]; final?: string }; workflow_writing?: string; workflow_problem?: string; changes_things?: boolean };
  const wantsPath = !adaptive && draftMode && !!plan && !plan.questions?.length && !!paths.changes_things && !paths.recipe && !paths.workflow_draft && !paths.workflow_writing && !paths.workflow_problem;
  const asked = useRef<string | null>(null);
  // How thoroughly its path is tested: the person's choice of time and cost against confidence.
  const [level] = useState<TestLevel>(((plan as { test_level?: TestLevel } | undefined)?.test_level) ?? 'standard');
  useEffect(() => {
    if (!wantsPath || asked.current === crew.id) return;
    asked.current = crew.id;
    api.draftWorkflow(crew.id).then(item => useAppStore.getState().upsertCrew(item)).catch(() => undefined);
  }, [wantsPath, crew.id]);

  if (!plan) return null;
  const draft = plan.draft;
  const firstRun = firstRunResult(plan);
  // Freeing space is answered once: a draft made before Mavo dropped the action that does the
  // same deletion as its own cleanup still lists it.
  const requestedActions = (draft.requested_actions as Requested[]).filter(a => !(a.operation === "windows.clean_temp" && draft.device_monitor?.clean_temp_days));
  const safeOps = requestedActions.map(a => a.operation).filter(op => SAFE_OPERATIONS.includes(op));
  const actingOps = requestedActions.map(a => a.operation).filter(op => ACTING_OPERATIONS.includes(op));
  const projectOps = requestedActions.map(a => a.operation).filter(op => PROJECT_OPERATIONS.includes(op));
  const sites = awaitingAnswers ? [] : sitesOf(crew.responsibilities, requestedActions);
  const requested = unique([...draft.requested_google_capabilities, ...draft.requested_google_resources.map(r => `${r}:read`)]) as GoogleCapability[];
  // Reading is chosen here; writing comes with the action allowed below (Send email brings
  // Gmail's send access): one choice, never the same thing asked twice.
  const readsAsked = requested.filter(c => !WRITES.test(c));
  const writesGiven = requested.filter(c => WRITES.test(c) && requestedActions.some(a => actions[a.operation]?.enabled && capabilityOf(a.operation) === c));
  const granted = unique([...caps.filter(c => !WRITES.test(c)), ...writesGiven]) as GoogleCapability[];
  const missing = granted.filter(c => !google.status?.capabilities?.includes(c));
  const usesBrowser = requestedActions.some(a => a.operation.startsWith("browser."));
  const directActions=requestedActions.filter(a=>![...safeOps,...actingOps,...projectOps].includes(a.operation));
  const changeOps = requestedActions.map(a => a.operation).filter(op => confirmable.includes(op) || mandatory.includes(op));
  const critiqueKey = draft.critique ? JSON.stringify(draft.critique.issues) : "";
  const critiqueOk = !draftMode || !draft.critique || draft.critique.verdict === "pass" || wentAhead === critiqueKey;
  const unanswered = draftMode ? [
    ...changeOps.filter(op => !chosen[op]).map(op => actionName(op)),
    ...(cleanup && cleanChoice === null ? [cleanupWords] : []),
  ] : [];
  const needed = draftMode ? [
    ...missingNeeds(requestedActions.filter(a => !changeOps.includes(a.operation) || actions[a.operation]?.enabled), actions, readsAsked, caps),
    ...requestedActions.filter(a => actions[a.operation]?.enabled && limitOpen(a, actions[a.operation])).map(a => `${actionName(a.operation)}: ${openLimit(a.operation)![1].toLowerCase()}`),
  ] : [];
  const blockers=setupBlockers(plan.missing).filter(item=>!granted.some(cap=>item===`Allow ${cap}`)&&!connectorCaps.some(cap=>item===`Allow ${cap}`)&&!requestedActions.some(action=>item===`Allow ${action.operation}`&&actions[action.operation]?.enabled)&&!(item==='Allow desktop updates'&&notifications));
  const samePermissions=!touched.current&&notifications===crew.permissions.includes('notifications:show')&&device===crew.permissions.includes('device:read')&&weather===crew.permissions.includes('weather:read')&&clean===crew.permissions.includes('device:clean_temp')&&[...connectorCaps].sort().join('|')===crew.permissions.filter(p=>p.startsWith('github:')||p.startsWith('feeds:')).sort().join('|');
  // The test can be skipped. One that changes things then asks before its first few changes.
  const testing = firstRun?.status === 'running';
  const blocked = testing;
  // The cases a tested path may get wrong, by name: the person decides knowing them.
  const weak = (firstRun?.tests ?? []).filter(t => !t.passed).map(t => t.name);
  // A draft that sends or books and whose plan Core writes: turned on directly, tested by choice.
  // What turning it on grants, in one line: the details fold away (granting is one step).
  const services = unique(requested.map(c => String(c).split(':')[0]));
  const READ_NAMES: Record<string, string> = { gmail: 'your Gmail', calendar: 'your Calendar', tasks: 'your Tasks', drive: 'your Drive', contacts: 'your contacts' };
  const doing = unique(requestedActions.map(a => actionName(a.operation).toLowerCase()));
  const grantLine = `It will ${services.length ? `read ${services.map(s => READ_NAMES[s] ?? s).join(' and ')}` : 'work'}${doing.length ? `, and ${doing.join(', ')}` : ''}.`;
  const direct = !adaptive && draftMode && !!paths.changes_things && !awaitingAnswers && (!!paths.workflow_draft || !!paths.workflow_writing || !!paths.recipe);
  const grant = draftMode && !!paths.changes_things && !awaitingAnswers && (services.length > 0 || doing.length > 0);
  // The path its tests passed, drawn: once there is one, it is what the crew runs.
  // Or the path written for this draft (Mavo drops one written for an earlier version of it).
  // What it really runs: a team as its team, never a path written for it that would not run.
  const flow = runPath(plan) as typeof paths.recipe;
  const shownFlow = !adaptive && flow?.steps?.length ? flow : null;
  // Its members' models, chosen on the one member map the card shows.
  const chooseModel = draftMode ? (key: string, routeId: string | null) => { setError(null); api.setAgentModel(crew.id, key, routeId).then(item => useAppStore.getState().upsertCrew(item)).catch(e => setError(e instanceof Error ? e.message : 'Could not change the model.')); } : undefined;
  // The guarded agent: no program is written for it, so there is nothing of its own to test.
  const deskStep = shownFlow?.steps?.find(s => s.automation === 'agent.desk');
  const desk = !!deskStep;
  // Its hours, shown only where they mean something: a crew that reads a calendar.
  const deskParams = deskStep && shownFlow?.steps?.some(s => s.source === 'calendar') ? (deskStep.params ?? {}) as DeskParams : null;
  const askFirst = plan.ask_first && firstRun?.status === 'skipped' ? ` It asks you before its first ${plan.ask_first.count} changes.` : '';

  function setGroup(ops: string[], enabled: boolean) {
    touched.current = true;
    setActions(prev => ({
      ...prev,
      ...Object.fromEntries(requestedActions.filter(a => ops.includes(a.operation)).map(a => [a.operation, { ...(prev[a.operation] ?? emptyRule()), enabled, mode: "restricted" as const, domains: a.domains ?? [], folders: a.folders ?? [], apps: appsOf(a), recipients: a.recipients ?? [], ask: prev[a.operation]?.ask ?? a.ask ?? false }])),
    }));
  }
  const groupOn = (ops: string[]) => ops.length > 0 && ops.every(op => actions[op]?.enabled);
  // What it changes, sends or deletes: each answered with its buttons. A saved agent shows what
  // it has; a draft shows nothing chosen until the person picks.
  function choiceOf(op: string): ChangeChoice | null {
    if (draftMode && !chosen[op]) return null;
    const rule = actions[op];
    return !rule?.enabled ? "off" : rule.ask || mandatory.includes(op) ? "ask" : "allow";
  }
  function chooseAction(op: string, value: ChangeChoice) {
    setChosen(prev => ({ ...prev, [op]: true }));
    setGroup([op], value !== "off");
    setActions(prev => ({ ...prev, [op]: { ...(prev[op] ?? emptyRule()), enabled: value !== "off", ask: value === "ask" } }));
  }

  async function save(skipTest = false) {
    const confirming=(!adaptive||composition?.agents.every(agent=>agent.planning_mode==='adaptive'))&&!skipTest&&firstRun?.status==='passed'&&firstRun.kind==='action_preview'&&!firstRun.confirmed&&samePermissions&&!!firstRun.adapter_id&&firstRun.generation!=null;
    setBusy(true); setError(null);
    try {
      const item = confirming
        ? await api.activateCrewPreview(crew.id,firstRun!.adapter_id!,firstRun!.generation!)
        : await api.setCrewAccess(crew.id, { capabilities: granted, connector_capabilities: connectorCaps, actions, notifications, device_metrics: device, temp_cleanup: !!cleanup && clean, temp_cleanup_ask: !!cleanup && cleanChoice === "ask", weather, route_id: route || null, skip_test: skipTest, test_level: level, ...(adaptive && draftMode ? { planning_mode: 'adaptive' as const } : {}) });
      if (notifications && delivery !== savedDelivery) {
        await api.setDelivery(item.id, delivery);
        if (item.configuration_plan) item.configuration_plan = { ...item.configuration_plan, delivery };
      }
      touched.current=false;
      if (draftMode && item.status !== "draft") celebrated.add(item.id);
      useAppStore.getState().upsertCrew(item);
    } catch (e) { if(confirming&&e instanceof ApiError&&e.status===409)touched.current=true;setError(e instanceof Error ? e.message : "Could not save."); }
    finally { setBusy(false); }
  }

  const summary = [kindLabel(crewKind(crew), crew), triggerLine({ ...crew, trigger_type: draft.trigger_type, schedule_time: draft.schedule_time ?? null, daily_triggers: draft.daily_triggers ?? [] } as CrewInstance), endLine(plan), sites[0], notifications && crew.template_id !== "schedule" ? "Desktop alerts" : null].filter(Boolean).join(" · ");

  // Added: no setup left to do. Its own card: who it is, that it is on, what it does, the facts
  // as chips, and one row of what to do next.
  if (!draftMode && !editing && !awaitingAnswers) {
    const facts = [
      { icon: <Users size={12} />, text: kindLabel(crewKind(crew), crew), tone: "" },
      firstRun?.status === "passed" ? { icon: <Check size={12} />, text: "Test passed", tone: "good" } : firstRun?.status === "skipped" ? { icon: <Check size={12} />, text: "On without a test", tone: "" } : null,
      { icon: <Clock size={12} />, text: [triggerLine(crew), endLine(plan)].filter(Boolean).join(" · "), tone: "" },
      crew.permissions.includes("notifications:show") ? { icon: <Bell size={12} />, text: "Desktop alerts", tone: "" } : null,
      plan.draft.requested_telegram ? { icon: <Send size={12} />, text: "Telegram", tone: "" } : null,
      sites[0] ? { icon: <Globe size={12} />, text: sites[0], tone: "" } : null,
      crew.hotkey ? { icon: <Keyboard size={12} />, text: crew.hotkey, tone: "" } : null,
    ].filter(Boolean) as { icon: ReactNode; text: string; tone: string }[];
    return <section className={"surface setup added-card" + (entering ? " setup-enter" : "")} aria-label={`${crew.name} is added`}>
      {(fresh || celebrating) && <Celebration seed={crew.id} name={crew.name} passed={celebrating} crew={crew} />}
      <div className="added-top">
        <span className="map-face lg has-bot" style={agentStyle(crew)}><CrewAvatar crew={crew} state={crew.is_running ? "ready" : "stopped"} /></span>
        <div className="min-w-0 flex-1">
          <h3>{crew.name}</h3>
          <p className="added-job">{crew.responsibilities}</p>
        </div>
        <span className="added-state" data-on={crew.is_running || undefined}><i />{crew.is_running ? "On" : "Stopped"}</span>
      </div>
      <ul className="added-facts">{facts.map(f => <li key={f.text} data-tone={f.tone || undefined}>{f.icon}{f.text}</li>)}</ul>
      <div className="added-actions">
        <button type="button" className="btn-primary" onClick={() => useAppStore.getState().openAgent(crew.id)}>Open its room<ArrowUpRight size={14} /></button>
        <button type="button" className="btn-quiet" onClick={() => setEditing(true)}>Edit</button>
        {onRefine && <button type="button" className="btn-quiet" onClick={() => onRefine(crew.id)}>Refine</button>}
      </div>
      {error && <p role="alert" className="notice error-notice mt-3">{error}</p>}
      {usesBrowser && sites.length > 0 && <div className="mt-3"><SignedInLine sites={sites} /></div>}
    </section>;
  }
  // What it may read, change or send: one row each, answered before it is turned on.
  const accessItems: NeedItem[] = [
    ...readsAsked.map(c => ({ key: c, text: `${SERVICE_NAMES[c.split(":")[0]] ?? plainAccess(c)}: ${permissionLabels[c] ?? plainAccess(c)}`, on: caps.includes(c),
      onChange: (v: boolean) => { touched.current = true; setCaps(prev => (v ? unique([...prev, c]) : prev.filter(x => x !== c)) as GoogleCapability[]); } })),
    ...requestedActions.flatMap(a => [changeOps.includes(a.operation)
      ? { key: a.operation, text: actionName(a.operation), on: !!actions[a.operation]?.enabled,
        choice: { value: choiceOf(a.operation), onChange: (v: ChangeChoice) => chooseAction(a.operation, v), alwaysAsks: mandatory.includes(a.operation) } }
      : { key: a.operation, text: actionName(a.operation), on: !!actions[a.operation]?.enabled,
        onChange: (v: boolean) => setGroup([a.operation], v) },
      // Once it is on: where it may act, each one its own switch.
      ...(!actions[a.operation]?.enabled ? [] : LIMIT_FIELDS.flatMap(([field, say]) => (a[field] ?? []).map(value => ({ key: `${a.operation}:${field}:${value}`, sub: true, text: say(value),
        on: (actions[a.operation]?.[field] ?? []).includes(value),
        onChange: (v: boolean) => { touched.current = true; setActions(prev => { const rule = prev[a.operation] ?? emptyRule(); const now = rule[field] ?? [];
          return { ...prev, [a.operation]: { ...rule, [field]: v ? unique([...now, value]) : now.filter(x => x !== value) } }; }); } })))),
      ...(!actions[a.operation]?.enabled || !openLimit(a.operation) || (a[openLimit(a.operation)![0]] ?? []).length ? [] : [{
        key: `${a.operation}:anywhere`, sub: true, text: openLimit(a.operation)![1], on: actions[a.operation]?.mode === "unrestricted",
        onChange: (v: boolean) => { touched.current = true; setActions(prev => ({ ...prev, [a.operation]: { ...(prev[a.operation] ?? emptyRule()), mode: v ? "unrestricted" : "restricted" } })); } }]),
    ]),
    ...(draft.requested_notifications ? [{ key: "alerts", text: "Show desktop alerts", on: notifications, onChange: (v: boolean) => { touched.current = true; setNotifications(v); } }] : []),
    ...(draft.requested_telegram ? [{ key: "telegram", text: "Send its alerts to your Telegram", on: notifications }] : []),
    ...(draft.requested_device_metrics ? [{ key: "device", text: "See how your computer is doing (space, memory, battery)", on: device, onChange: (v: boolean) => { touched.current = true; setDevice(v); } }] : []),
    ...(cleanup ? [{ key: "cleanup", text: cleanupWords, on: clean, choice: { value: cleanChoice, onChange: chooseClean } }] : []),
    ...(draft.requested_weather ? [{ key: "weather", text: "Read weather forecasts", on: weather, onChange: (v: boolean) => { touched.current = true; setWeather(v); } }] : []),
    ...groupedAccess(draft.requested_connector_capabilities ?? []).map(c => ({ key: c, text: plainAccess(c), on: c.startsWith("feeds:") ? connectorCaps.some(x => x.startsWith("feeds:")) : connectorCaps.includes(c),
      onChange: (v: boolean) => { touched.current = true; setConnectorCaps(prev => v ? unique([...prev, ...(c.startsWith("feeds:") ? (draft.requested_connector_capabilities ?? []).filter(x => x.startsWith("feeds:")) : [c])]) : prev.filter(x => c.startsWith("feeds:") ? !x.startsWith("feeds:") : x !== c)); } })),
  ];
  // The finer controls: where it may act, which sites, which folders. A saved agent's access
  // lives here; a draft's is answered in Access above, these wait under More.
  const fineAccess = <>
    {readsAsked.length > 0 && <div><h4 className="group-title">What it can read</h4><PermissionPicker value={caps.filter(c => !WRITES.test(c))} suggested={readsAsked} allowed={readsAsked} disabled={busy} onChange={value=>{touched.current=true;setCaps(value);}} /></div>}
    {!!draft.requested_connector_capabilities?.length && <div><h4 className="group-title">Accounts</h4><ConnectorPermissions value={connectorCaps} onChange={setConnectorCaps} allowed={draft.requested_connector_capabilities} /><button className="btn-quiet mt-2" onClick={() => useAppStore.getState().setPage("resources")}>Connect in Resources</button></div>}
    {(actingOps.length > 0 || projectOps.length > 0 || draft.requested_device_metrics || draft.requested_weather || (cleanup && !draftMode)) && !loading && <div className="list-card">
      {projectOps.length > 0 && <Row title="Make files and run scripts" hint="Each script run asks you first."><Switch on={groupOn(projectOps)} onChange={v => setGroup(projectOps, v)} /></Row>}
      {actingOps.length > 0 && <Row title={"Click and type on " + (unique(requestedActions.filter(a => actingOps.includes(a.operation)).flatMap(a => a.domains ?? [])).join(", ") || "the site")} hint="Never passwords."><Switch on={groupOn(actingOps)} onChange={v => setGroup(actingOps, v)} /></Row>}
      {draft.requested_device_metrics && <Row title="See how your computer is doing"><Switch on={device} onChange={setDevice} /></Row>}
      {cleanup && !draftMode && <Row title={cleanupWords}><ChangeButtons value={cleanChoice} onChange={chooseClean} label={cleanupWords} /></Row>}
      {draft.requested_weather && <Row title="Read weather forecasts"><Switch on={weather} onChange={setWeather} /></Row>}
    </div>}
    {!!directActions.length&&!loading&&<div><h4 className="group-title">What it can change</h4><div className="space-y-3">{directActions.map(action=><div key={action.operation} className="rounded-xl border border-line p-4"><p className="mb-2 text-sm">{actionName(action.operation)}</p><ActionAccessEditor operation={action.operation} canAsk={!draftMode&&confirmable.includes(action.operation)} value={actions[action.operation]??emptyRule()} onChange={value=>{touched.current=true;setActions(previous=>({...previous,[action.operation]:value}));}}/></div>)}</div></div>}
  </>;
  const howItWorks = (plan as { pipeline?: string }).pipeline === 'three_stage' ? <AgentFlow crew={crew} />
    : shownFlow ? <WorkflowFlow steps={shownFlow.steps!} final={shownFlow.final} actions={requestedActions.map(a => a.operation)}/>
    : adaptive ? <CrewMembers crew={crew} expanded onModel={chooseModel} /> : null;
  const turnOnDisabled = direct
    ? busy || loading || policyError || testing || !shownFlow || needed.length > 0 || unanswered.length > 0 || !critiqueOk
    : busy || loading || policyError || blocked || testing || !!plan.questions?.length || needed.length > 0 || unanswered.length > 0 || !critiqueOk;

  return <section className={"surface setup setup-card birth" + (fresh ? " birth-added" : "") + (entering ? " setup-enter" : "")} aria-label="Crew setup">
    {(fresh || celebrating) && <Celebration seed={crew.id} name={crew.name} passed={celebrating} crew={crew} />}
    <header className="sc-head">
      <span className={"map-face lg has-bot" + (entering ? " orb-forming" : "")} style={agentStyle(crew)}><CrewAvatar crew={crew} state={testing ? "working" : "ready"} /></span>
      <div className="sc-title">
        <h3><TypedText text={crew.name} animate={entering} /></h3>
        {!awaitingAnswers && <p>{summary}</p>}
      </div>
      <span className="setup-state">{draftMode ? "Draft" : "Added"}</span>
      {!draftMode && <button className="btn-quiet !p-1.5" aria-label={"Open " + crew.name} onClick={() => useAppStore.getState().openAgent(crew.id)}><ArrowUpRight size={14} /></button>}
    </header>

    {awaitingAnswers && <p className="sc-question">{plan.questions?.[0] ?? "Answer in chat."}</p>}
    {awaitingAnswers && !!plan.question_choices?.length && <SetupChoices crewId={crew.id} choices={plan.question_choices} />}

    {draftMode && !awaitingAnswers && <Understood text={draft.responsibilities} onChange={onRefine ? () => onRefine(crew.id) : undefined} />}
    {draftMode && !awaitingAnswers && draft.critique && <CritiqueNote key={critiqueKey} critique={draft.critique} crewId={crew.id} onGoAhead={() => setWentAhead(critiqueKey)} />}
    {/* Nothing to switch on before the person has decided on what the critic found. */}
    {draftMode && !awaitingAnswers && critiqueOk && <NeedsList required items={accessItems} />}

    {testing && <TestingNote sample={firstRun?.tested_with === "sample"} run={firstRun?.status === "running" ? firstRun : undefined} />}
    {firstRunLine(firstRun) && <p className="sc-line" role="status">{firstRunLine(firstRun)}{askFirst}</p>}
    {draftMode && firstRun?.teach && firstRun.status === 'failed' && <TeachIt crewId={crew.id} job={draft.responsibilities} message={firstRun.message} busy={busy} onTestAgain={() => void save()} />}
    {weak.length > 0 && (firstRun?.status === 'partial' || firstRun?.status === 'failed') && <div className="sc-line">
      <p>It may not handle these well:</p>
      <ul className="mt-1 list-inside list-disc text-zinc-500">{weak.slice(0, 5).map(name => <li key={name}>{name}</li>)}</ul>
      {firstRun?.status === 'partial' && draftMode && <button type="button" className="btn-secondary mt-2" disabled={busy || needed.length > 0} onClick={() => { setBusy(true); setError(null); api.acceptWorkflow(crew.id).then(item => useAppStore.getState().upsertCrew(item)).catch(e => setError(e instanceof Error ? e.message : 'Could not turn it on.')).finally(() => setBusy(false)); }}>Turn it on anyway</button>}
    </div>}
    <FirstRunReads result={firstRun}/>
    {firstRun?.preview && firstRun.kind!=='action_preview' && firstRun.tested_with!=='sample' && <div className="mt-3"><Report compact text={firstRun.preview} /></div>}
    {firstRun?.status === 'passed' && firstRun.repeat && <RepeatLine repeat={firstRun.repeat} />}
    {firstRun?.status === 'passed' && !!firstRun.routine?.length && <p className="setup-routine"><span>Its routine</span>{firstRun.routine.join(' → ')}</p>}
    {desk && deskParams && <DeskSettingsLine crewId={crew.id} params={deskParams} />}
    {!editing && !plan.questions?.length && !!plan.missing?.length && <div className="notice mt-4">{plainAccessText(plan.missing[0])}</div>}

    {editing && !awaitingAnswers && critiqueOk && <div className="sc-body">
      {!routes.length && <div className="notice"><p>Add a model first.</p><button type="button" className="btn-secondary mt-2" onClick={() => useAppStore.getState().setPage("settings")}>Add a model</button></div>}
      {loading && <p role="status" className="sc-line flex items-center gap-2"><LoaderCircle size={13} className="animate-spin" />Loading…</p>}
      {missing.length > 0 && <div className="notice"><p>Connect Google to continue.</p><button className="btn-secondary mt-2" disabled={google.pending || google.busy} onClick={() => void google.connect({ capabilities: granted })}>{google.pending ? "Connecting…" : "Connect Google"}</button></div>}
      {!draftMode && fineAccess}
      {!direct&&blocked&&blockers.length>0&&<div className="notice" role={'setup_confirmed' in plan&&plan.setup_confirmed?'alert':'status'}><p>To turn it on, first:</p><ul className="mt-2 list-inside list-disc">{blockers.map(item=><li key={item}>{readableBlocker(item)}</li>)}</ul></div>}
      {firstRun?.status==='failed'&&firstRun.kind!=='workflow'&&<p role="alert" className="notice error-notice">Trying it didn’t work: {plainAccessText(plainError(firstRun.message))}</p>}
      <CrewChangePreview result={firstRun}/>
      {!draftMode && needed.length > 0 && !loading && <p className="notice needs-first" role="status">Allow first: {needed.join(", ")}.</p>}
      {!adaptive && !shownFlow && paths.workflow_writing && draftMode && !direct && <p className="sc-line" role="status">Writing its plan…</p>}
      {!adaptive && !shownFlow && paths.workflow_problem && draftMode && <p className="sc-line">Its plan could not be written. <button type="button" className="btn-quiet !px-0" onClick={() => { asked.current = null; api.draftWorkflow(crew.id).then(item => useAppStore.getState().upsertCrew(item)).catch(() => undefined); }}>Try again</button></p>}

      <div className="sc-foot">
        <button className="btn-primary" disabled={draftMode ? turnOnDisabled : busy || loading || policyError || blocked}
          title={unanswered.length ? "Choose Ask, Allow or Off for each change" : needed.length ? "Switch on: " + needed.join(", ") : undefined}
          onClick={() => void (draftMode ? save(direct ? true : firstRun?.status !== 'passed') : save())}>
          {(busy || loading) && <LoaderCircle size={13} className="animate-spin" />}{!draftMode ? "Save" : direct && !shownFlow ? "Writing its plan…" : "Turn it on"}
        </button>
        {policyError&&<button type="button" className="btn-secondary" onClick={()=>{setLoading(true);setError(null);setPolicyRetry(value=>value+1);}}>Retry</button>}
        {sites.map(host => <SignInLink key={host} host={host} />)}
        {draftMode && <button type="button" className="btn-quiet sc-discard" onClick={() => setDeleting(true)}>Discard</button>}
      </div>

      <details className="setup-more"><summary>More</summary>
        <div className="mt-4 space-y-4">
          {howItWorks && <div><h4 className="group-title">How it works</h4>{howItWorks}</div>}
          {!shownFlow && !adaptive && <CrewMembers crew={crew} onModel={chooseModel}/>}
          {!loading && (safeOps.length > 0 || crew.template_id !== "schedule") && <div className="list-card">
            {safeOps.length > 0 && <Row title={describeSafe(requestedActions.filter(a => safeOps.includes(a.operation)))}><Switch on={groupOn(safeOps)} onChange={v => setGroup(safeOps, v)} /></Row>}
            {crew.template_id !== "schedule" && <Row title="Tell me on my desktop" hint={alertHint(notifications, delivery)}><Switch on={notifications} onChange={setNotifications} /></Row>}
            {crew.template_id !== "schedule" && notifications && <Row title="When">
              <div className="segmented" role="group" aria-label="When its desktop alerts come">
                {([["now", "Right away"], ["summary", "In Mavo's summary"]] as const).map(([id, label]) =>
                  <button key={id} type="button" aria-pressed={delivery === id} onClick={() => { touched.current = true; setDelivery(id); }}>{label}</button>)}
              </div>
            </Row>}
            {crew.template_id !== "schedule" && <TelegramRow crew={crew} alerts={notifications} />}
          </div>}
          {!!firstRun?.tests?.length && firstRun.status !== 'running' && <div><h4 className="group-title">Tests</h4>
            <ul className="space-y-2 text-[13px] text-zinc-400">{firstRun.tests.map(t => <li key={t.name}>
              <span>{`${t.passed ? '✓' : '✗'} ${t.name}`}</span>
              {!t.passed && <span className="block pl-4 text-zinc-500">
                {t.email && <span className="block">{t.email}</span>}
                {t.expected && <span className="block">{`Should: ${t.expected.join(', ')}`}</span>}
                {t.did && <span className="block">{`Did: ${t.did.join(', ')}`}</span>}
                {(t.stopped?.length ? t.stopped : t.problems).slice(0, 2).map(line => <span key={line} className="block">{t.stopped?.length ? `Stopped at ${line}` : line}</span>)}
              </span>}
            </li>)}</ul></div>}
          <details className="setup-more"><summary>Advanced</summary><div className="mt-4 space-y-4">
            <p className="whitespace-pre-wrap text-[13px] leading-6 text-zinc-400">{crew.responsibilities}</p>
            {!draftMode && requestedActions.length > directActions.length && <div className="space-y-3">{requestedActions.filter(a=>!directActions.includes(a)).map(a => <div key={a.operation} className="rounded-xl border border-line p-4"><p className="mb-3 text-xs font-medium">{actionName(a.operation)}{savedOperations.includes(a.operation) && <span className="ml-2 badge">Already allowed</span>}</p><ActionAccessEditor operation={a.operation} canAsk={!draftMode&&confirmable.includes(a.operation)} value={actions[a.operation] ?? { ...emptyRule(), folders: a.folders ?? [], domains: a.domains ?? [], apps: a.apps ?? [], recipients: a.recipients ?? [] }} onChange={v => { touched.current = true; setActions({ ...actions, [a.operation]: v }); }} /></div>)}</div>}
            {usesBrowser && <div><h4 className="group-title">Site uses a password?</h4><SaveLoginForm compact defaultSite={siteGuess(crew.responsibilities, requestedActions)} /></div>}
          </div></details>
        </div>
      </details>
    </div>}

    {!awaitingAnswers && !editing && <div className="sc-foot">
      <button className="btn-quiet" onClick={() => setEditing(true)}>Edit</button>
      {onRefine && !draftMode && <button className="btn-quiet" onClick={() => onRefine(crew.id)}>Refine</button>}
      {draftMode && <button className="btn-quiet" onClick={() => setDeleting(true)}>Discard</button>}
    </div>}
    {error && <p role="alert" className="notice error-notice mt-3">{error}</p>}
    {!awaitingAnswers && (google.error || google.status?.error) && <p role="alert" className="notice error-notice mt-3">{google.error || google.status?.error}</p>}
    {awaitingAnswers && draftMode && <div className="sc-foot"><button className="btn-quiet" onClick={() => setDeleting(true)}>Discard</button></div>}
    {!draftMode && !awaitingAnswers && usesBrowser && sites.length > 0 && <div className="mt-4"><SignedInLine sites={sites} /></div>}
    {deleting && <DeleteCrewDialog crew={crew} onClose={() => setDeleting(false)} />}
  </section>;
}

/** A setup question's options as buttons: the one pressed is sent as the answer, as if typed. */
function SetupChoices({ crewId, choices }: { crewId: string; choices: string[] }) {
  const [sent, setSent] = useState<string | null>(null);
  const chat = useAppStore(s => s.conversations.find(c => c.id === s.activeConversationId) ?? null);
  if (!chat) return null;
  return <div className="setup-choices" role="group" aria-label="Pick one">
    {choices.map((choice, i) => <button key={choice} type="button" className={i === 0 ? "btn-primary" : "btn-secondary"} disabled={!!sent}
      onClick={() => { setSent(choice); void import("../lib/chatController").then(m => m.sendCoreMessage(chat, choice, crewId)); }}>{choice}</button>)}
  </div>;
}

/** What a new agent still needs the person to allow before it can be turned on: each action it
 *  asked for and each thing it asked to read, by name. */
export function missingNeeds(requested: { operation: string }[], actions: Record<string, { enabled?: boolean } | undefined>, reads: string[], caps: string[]): string[] {
  return [
    ...requested.filter(a => !actions[a.operation]?.enabled).map(a => actionName(a.operation)),
    ...reads.filter(c => !caps.includes(c)).map(c => `${SERVICE_NAMES[c.split(":")[0]] ?? plainAccess(c)}: ${permissionLabels[c as keyof typeof permissionLabels] ?? plainAccess(c)}`),
  ];
}

/** "Allow gmail:read" as a person reads it: "Allow it to read inbox headers". */
function readableBlocker(item: string): string {
  const grant = /^Allow ([a-z]+:[a-z]+)$/.exec(item)?.[1] as keyof typeof permissionLabels | undefined;
  if (grant && permissionLabels[grant]) return "Allow it to " + permissionLabels[grant].charAt(0).toLowerCase() + permissionLabels[grant].slice(1);
  const op = /^Allow (\w+\.\w+)$/.exec(item)?.[1];
  if (op) return "Allow it to " + actionName(op).charAt(0).toLowerCase() + actionName(op).slice(1);
  // "Review github.create_issue repositories limits": which places it may do that, in words.
  const limits = /^Review (\w+\.\w+) (\w+) limits$/.exec(item);
  if (limits) return `Check where it may ${actionName(limits[1]).charAt(0).toLowerCase() + actionName(limits[1]).slice(1)} (${limits[2]})`;
  return plainText(item);
}
