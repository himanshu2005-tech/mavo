import { ShownStepsLine } from "./ShownStepsLine";
import { LoaderCircle, MousePointerClick, Play, RotateCw, Settings2, Square } from "lucide-react";
import { siteOf } from "./DriveBot";
import { useState } from "react";
import { api } from "../lib/api";
import { useAppStore } from "../store/app";
import type { CrewInstance } from "../types";
import { agentState } from "./AgentGraph";
import { AgentOrbit, appsOf } from "./Constellation";
import { nextRun } from "./CrewQuickList";
import { ago } from "./DesktopUpdateCard";
import { waitingCount } from "./Rooms";
import { QuestionAnswer } from "./AlertAnswer";
import { CrewAsk } from "./CrewAsk";
import { AgentInstructions } from "./AgentInstructions";
import { triggerLine } from "./CrewCard";
import { CrewGrants } from "./CrewGrants";
import { Notes, Preferences } from "./CrewDetail";
import { RunHistory } from "./RunHistory";
import { ToolCatalog } from "./ToolCatalog";
import { AgentAccessPanel } from './AgentAccessPanel';
import { TaskAnswer } from "./TaskAnswer";
import { NeedsAccess, needsAccess } from "./NeedsAccess";
import { RoomMap, progressLines } from "./RoomMap";
import { useRoomUpdates } from "./RoomUpdates";
import { useGoogleConnection } from "../lib/useGoogleConnection";
import { CrewReplyBox } from "./CrewReplyBox";
import { LimitCard, limitOf } from "./LimitCard";
import { HandoverCard } from "./LinePanel";
import { WaitingChanges } from "./WaitingChanges";
import { workerLabel } from "../lib/crewStatus";

const refresh = () => void api.crew().then(all => useAppStore.getState().setCrew(all)).catch(() => undefined);

/** One agent's room: on the left, everything it did and needs, in order, as a timeline you read
 *  top to bottom, and the box to talk to it at the end; on the right, its line map, lit as it
 *  works. Earlier work, its latest report (or what it is
 *  doing now), then whatever waits for you (a question with its answers, a change to Run or
 *  Deny), then your conversation with it. Its settings open from the gear. */
/** What a run is doing, as lines under the message that started it: the steps it has done, the
 *  one it is on, then what that step says it is doing. */
export function liveLines(cycle: CrewInstance["cycle"]): string[] | undefined {
  if (!cycle) return undefined;
  if (cycle.asked) return progressLines(cycle.thoughts);
  const done = cycle.steps.filter(s => s.status === "done").map(s => s.title);
  const now = cycle.steps.find(s => s.status === "running" || s.status === "asking");
  // The step it is on is the live line (with what it says it is doing), never ticked off.
  const said = progressLines(cycle.thoughts).at(-1);
  const live = now ? (said ? `${now.title} · ${said}` : now.title) : said;
  return [...done, ...(live ? [live] : [])];
}

export function AgentRoom({ crew, onSettings }: { crew: CrewInstance; onSettings: () => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [instructionsOpen, setInstructionsOpen] = useState(false);
  const state = agentState(crew);
  const google = useGoogleConnection();

  async function toggle() {
    setBusy(true); setError(null);
    try { useAppStore.getState().upsertCrew(crew.is_running ? await api.stopCrew(crew.id) : await api.startCrew(crew.id)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not change it."); }
    finally { setBusy(false); }
  }
  // Check now is a message in the room: "Check now", its steps as they happen, then its answer.
  const [reload, setReload] = useState(0);
  const updates = useRoomUpdates(crew, reload);
  async function stopRun() {
    if (!crew.cycle) return;
    await api.stopTask(crew.cycle.run_id);
    setReload(n => n + 1); refresh();
  }
  // Let me drive: the person goes to the page themselves (signing in on the way) and presses Read
  // on the bot floating on their screen; the agent reads just that page.
  const browses = crew.permissions.includes("action:browser.open");
  async function drive() {
    setBusy(true); setError(null); setNote(null);
    try {
      await api.driveStart(crew.id, siteOf(crew.responsibilities) || "https://www.google.com");
      setNote("Go to the page in Mavo's window, then press Read on the bot at the corner of your screen. Press Record first to have it repeat your clicks on every run.");
    }
    catch (e) { setError(e instanceof Error ? e.message : "Could not open Mavo's browser."); }
    finally { setBusy(false); }
  }
  async function check() {
    setBusy(true); setError(null); setNote(null);
    try {
      if (!crew.is_running) useAppStore.getState().upsertCrew(await api.startCrew(crew.id));
      const requested = await api.crewRunNow(crew.id);
      if (!requested.pending) throw new Error(requested.answer || "This agent could not start a new run.");
      setReload(n => n + 1); refresh();
    }
    catch (e) { setError(e instanceof Error ? e.message : "Could not check it."); }
    finally { setBusy(false); }
  }

  const needs = !crew.held && !limitOf(crew) && (crew.question || (crew.asks?.length ?? 0) > 0);
  const cycle = crew.cycle;
  const waits = <>
    {needsAccess(crew, google.status) && <div className="room-card"><NeedsAccess crew={crew} google={google} onSettings={onSettings} /></div>}
    {crew.held && <div className="room-card"><HandoverCard crew={crew} /></div>}
    {!crew.held && limitOf(crew) && <div className="room-card"><LimitCard crew={crew} /></div>}
    {needs && <div className="room-card room-needs" aria-label="It needs you">
      {crew.question && <><p className="room-question">{crew.question}</p><WaitingChanges crewId={crew.id} onAnswered={refresh} /><CrewReplyBox crew={crew} /></>}
      {crew.asks?.map(ask => <div key={ask.id} className="room-ask"><p className="room-question">{ask.question}</p>
        <QuestionAnswer id={ask.id} choices={ask.choices} onAnswered={refresh} /></div>)}
    </div>}
    {cycle?.question && cycle.question_step && <div className="room-card room-needs room-ask"><p className="room-question">{cycle.question}</p>
      <TaskAnswer runId={cycle.run_id} stepId={cycle.question_step} onAnswered={refresh} /></div>}
    {note && <p className="room-note" role="status">{note}</p>}
    {error && <p className="room-error" role="alert">{error}</p>}
  </>;
  return <section className="room" data-editing={instructionsOpen} aria-label={crew.name}>
    <header className="room-head agent-hero" data-state={state}>
      <div className="agent-hero-who">
        <span className="agent-hero-state" data-state={state}><i />{workerLabel(crew)}</span>
        <h2>{crew.name}</h2>
        <p className="room-sub">{triggerLine(crew)}{crew.hotkey && <> · <kbd className="hotkey-keys hotkey-small" title={`Press ${crew.hotkey} anywhere to run it now`}>{crew.hotkey.split("+").map(k => <span key={k}>{k}</span>)}</kbd></>}</p>
        <div className="room-tools">
          <button type="button" className="btn-quiet !py-1.5" aria-expanded={instructionsOpen} onClick={()=>setInstructionsOpen(v=>!v)}>Instructions</button>
          {crew.trigger_type !== "daily" && <button className="btn-quiet !py-1.5" disabled={busy || crew.runtime_state === "working"} title={!crew.is_running?'Starts this agent and resumes its schedule':undefined} onClick={() => void check()}>
            <RotateCw size={13} className={crew.runtime_state === "working" ? "animate-spin" : ""} />Run now</button>}
          {browses && <button className="btn-quiet !py-1.5" disabled={busy || crew.runtime_state === "working"} title="Open the site, go to the page yourself, then press Read: it reads just that page" onClick={() => void drive()}>
            <MousePointerClick size={13} />Let me drive</button>}
          <button className="btn-secondary !py-1.5" disabled={busy} title={crew.is_running ? "Stop this agent and pause future runs" : "Start this agent"} onClick={() => void toggle()}>
            {busy ? <LoaderCircle size={13} className="animate-spin" /> : crew.is_running ? <Square size={12} /> : <Play size={12} />}{crew.is_running ? "Stop" : "Start"}</button>
          <button className="btn-quiet !p-1.5" aria-label="Its settings" title="Its settings" onClick={onSettings}><Settings2 size={15} /></button>
        </div>
      </div>
      <div className="agent-hero-map"><AgentOrbit crew={crew} /></div>
      <dl className="agent-hero-facts">
        <div><dt>Next run</dt><dd>{crew.status === "draft" ? "—" : nextRun(crew).text}</dd></div>
        <div><dt>Last run</dt><dd>{crew.last_run_at ? ago(crew.last_run_at) : "Not yet"}</dd></div>
        <div><dt>Waiting for you</dt><dd data-tone={waitingCount(crew) ? "warn" : undefined}>{waitingCount(crew)}</dd></div>
        <div><dt>Works with</dt><dd>{appsOf(crew).length ? appsOf(crew).map(a => a.name).join(", ") : "Nothing yet"}</dd></div>
      </dl>
    </header>
    {browses && <ShownStepsLine crewId={crew.id} reload={reload} />}

    <div className="room-body">
    {/* Left: the conversation only. What waits for you arrives in it like a message; the box
        stays at the bottom. Right: what it does and everything it did. */}
    <div className="room-chat">
      <AgentInstructions key={`instructions:${crew.id}`} crew={crew} open={instructionsOpen} onClose={()=>setInstructionsOpen(false)} onSaved={()=>{setReload(n=>n+1);refresh();}} onRun={check} onAccess={onSettings} busy={busy}/>
      <CrewAsk key={crew.id} crewId={crew.id} name={crew.name} readOnly={crew.trigger_type === "daily"} onEditInstructions={()=>setInstructionsOpen(true)} onPreference={refresh} steps={liveLines(crew.cycle)} live={crew.cycle} onStop={stopRun} updates={updates.updates} reload={reload}>
        {updates.error && <p role="status">{updates.error}</p>}<CrewGrants crew={crew} />{waits}
      </CrewAsk>
    </div>
    <RoomMap crew={crew}>
      <AgentAccessPanel key={crew.id} crew={crew} onSettings={onSettings} />
      <details className="agent-panel-details"><summary>History &amp; advanced</summary>
        <div className="room-past"><RunHistory crew={crew} /></div>
        <Notes crew={crew} /><Preferences crew={crew} />
        <ToolCatalog key={crew.id} crewId={crew.id} />
      </details>
    </RoomMap>
    </div>
  </section>;
}
