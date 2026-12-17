import { Cloud, Cpu, ListChecks, MessageCircle, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { api } from "../lib/api";
import { connectionInventory } from "../lib/connectionInventory";
import { identityColor, identityStyle } from "../lib/identityColors";
import { routeAvailability, usesModel } from "../lib/modelMap";
import { taskOnMap, visibleTasks, type TaskOnMap } from "../lib/taskTeams";
import { useAppStore } from "../store/app";
import type { CrewInstance, MemoryFact, PoolResource, TaskRun } from "../types";
import { AgentGraph, useGraphModel, type Brain, type Selection } from "./AgentGraph";
import { AgentTraffic, useAgentMessages } from "./AgentTraffic";
import { MemberPanel } from "./CrewMembers";
import { ErrorBoundary } from "./ErrorBoundary";
import { AgentPanel, MePanel, NodePanel } from "./GraphPanels";
import { TaskRunCard } from "./TaskRunCard";

/** The map: you, your agents, and what each one uses, as a picture. A panel opens for whatever
 *  you pick. One of two ways to see your agents (the list is the other). */
export function AgentsMap({ previewTasks, onRun, query }: { previewTasks?: TaskRun[]; onRun: (id: string) => Promise<void>; query: string }) {
  const { crew, setupDrafts, execution } = useAppStore(useShallow(s => ({ crew: s.crew, setupDrafts: s.setupDrafts, execution: s.execution })));
  const [selection, setSelection] = useState<Selection>(null);
  const messages = useAgentMessages();
  const [poolResources, setPoolResources] = useState<PoolResource[]>([]);
  const [connectionsLoading, setConnectionsLoading] = useState(true);
  const [connectionsError, setConnectionsError] = useState<string | null>(null);
  useEffect(() => {
    let live = true, inFlight = false;
    const epoch = useAppStore.getState().workspaceEpoch;
    const refresh = async () => {
      if (inFlight || document.hidden) return; inFlight = true;
      const current = () => live && epoch === useAppStore.getState().workspaceEpoch;
      const results = await Promise.allSettled([api.routes(), api.pool()]);
      if (current()) {
        if (results[0].status === "fulfilled") useAppStore.getState().setRoutes(results[0].value);
        if (results[1].status === "fulfilled") setPoolResources(results[1].value.resources ?? []);
        setConnectionsError(results.some(r => r.status === "rejected") ? "Could not refresh connections. Saved entries may be out of date." : null);
        setConnectionsLoading(false);
      }
      inFlight = false;
    };
    void refresh(); const timer = window.setInterval(() => void refresh(), 10000);
    const focus = () => void refresh(); window.addEventListener("focus", focus);
    return () => { live = false; window.clearInterval(timer); window.removeEventListener("focus", focus); };
  }, []);
  const inventory = useMemo(() => connectionInventory(poolResources), [poolResources]);
  const [me, setMe] = useState("You");
  const [memory, setMemory] = useState<MemoryFact[]>([]);
  // One-time tasks (a build, a research job) as temporary teams: looked at often while one works.
  const [taskRuns, setTaskRuns] = useState<TaskRun[]>([]);
  useEffect(() => {
    if (previewTasks) { setTaskRuns(previewTasks); return; }
    let active = true, timer = 0;
    const load = async () => {
      let busy = false;
      try { const runs = await api.tasks(); if (active) setTaskRuns(runs); busy = runs.some(r => r.status === "running"); } catch { /* not up yet */ }
      if (active) timer = window.setTimeout(() => void load(), busy ? 4000 : 15000);
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [previewTasks]);
  const tasks = useMemo(() => visibleTasks(taskRuns).map(taskOnMap), [taskRuns]);
  const model = useGraphModel(crew, setupDrafts, inventory);
  const routes = useAppStore(s => s.routes);
  const providers = useAppStore(s => s.status?.providers);
  const workspaceEpoch = useAppStore(s => s.workspaceEpoch);
  const [routeChecks, setRouteChecks] = useState<Record<string, { signature: string; connected: boolean; epoch: number }>>({});
  const brains = useMemo(() => routes.map(r => {
    const signature = `${r.provider}:${r.model}:${r.updated_at}`;
    const checked = routeChecks[r.id];
    return { id: r.id, name: r.name, provider: r.provider, model: r.model, signature,
      connected: checked?.epoch === workspaceEpoch && checked.signature === signature ? checked.connected : routeAvailability(r, providers) };
  }), [routes, providers, routeChecks, workspaceEpoch]);
  const routeChecked = (route: Brain, connected: boolean) => setRouteChecks(previous => ({ ...previous, [route.id]: { signature: route.signature ?? "", connected, epoch: workspaceEpoch } }));
  useEffect(() => { api.googleStatus().then(s => { if (s.name?.trim()) setMe(s.name.trim()); }).catch(() => undefined); }, []);
  useEffect(() => {
    const load = () => { api.memory().then(setMemory).catch(() => undefined); };
    load();
    const timer = window.setInterval(load, 15000);
    window.addEventListener("focus", load);
    return () => { window.clearInterval(timer); window.removeEventListener("focus", load); };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("[role=dialog][aria-modal=true]")) setSelection(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const hits = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return null;
    const agents = new Set(model.ordered.filter(c => (c.name + " " + c.responsibilities).toLowerCase().includes(q)).map(c => c.id));
    const keys = new Set(model.outer.filter(n => n.label.toLowerCase().includes(q)).map(n => n.key));
    return { agents, keys };
  }, [query, model]);

  const agent = selection?.kind === "agent" ? model.ordered.find(c => c.id === selection.id) : undefined;
  const memberCrew = selection?.kind === "member" ? model.ordered.find(c => c.id === selection.crewId) : undefined;
  const member = selection?.kind === "member" ? memberCrew?.agents?.find(a => a.id === selection.id) : undefined;
  const node = selection?.kind === "resource" || selection?.kind === "action" ? model.outer.find(n => n.key === selection.key && n.kind === selection.kind) : undefined;
  const close = () => setSelection(null);
  const taskShown = selection?.kind === "task" ? tasks.find(t => t.run.id === selection.id) : undefined;
  const brainShown = selection?.kind === "route" ? brains.find(b => "route:" + b.id === selection.key) : undefined;
  const panel = selection?.kind === "me" ? <MePanel me={me} memory={memory} agents={crew.length} onClose={close}
      onRemember={async text => setMemory(await api.addMemory(text))} onForget={async id => setMemory(await api.forgetMemory(id))} />
    : agent ? <AgentPanel crew={agent} onClose={close} />
    : member && memberCrew ? <MemberPanel crew={memberCrew} agent={member} onClose={close} />
    : selection?.kind === "task" && taskShown ? <TaskPanel task={taskShown} onClose={close} onDeleted={id => { setTaskRuns(runs => runs.filter(r => r.id !== id)); close(); }} />
    : brainShown ? <RoutePanel key={workspaceEpoch + brainShown.id + brainShown.signature} route={brainShown} all={brains} crews={model.ordered} onTest={routeChecked} onPick={id => setSelection({ kind: "agent", id })} onClose={close} />
    : selection?.kind === "handoff" ? <section className="p-5"><button className="btn-quiet" onClick={close}>Close</button><h3 className="mb-3">Dependency & delivery</h3><p className="text-sm text-zinc-400 mb-3">Work passes between these agents under each agent’s existing access.</p><AgentTraffic messages={messages.filter(m => [`${m.sender.replace(/^crew:/, "")}|${m.recipient.replace(/^crew:/, "")}`, `${m.recipient.replace(/^crew:/, "")}|${m.sender.replace(/^crew:/, "")}`].includes(selection.key))} /></section>
    : node ? <NodePanel node={node} crews={model.ordered} onPick={id => setSelection({ kind: "agent", id })} onClose={close} />
    : null;

  return <div className="agents-map home" data-view="map">
    <div className="home-stage" aria-label="Map of your agents">
      <ErrorBoundary><AgentGraph crews={crew} drafts={setupDrafts} me={me} memory={memory} selection={selection} hits={hits} inset={panel ? 424 : 0} onSelect={setSelection} onRun={onRun} tasks={tasks} routes={brains} execution={execution} messages={messages} inventory={inventory} connectionsLoading={connectionsLoading} connectionsError={connectionsError}
        onNew={() => useAppStore.getState().startAgentInChat()} /></ErrorBoundary>
      {panel && <aside className="graph-side" aria-label="Details"><ErrorBoundary key={JSON.stringify(selection)}>{panel}</ErrorBoundary></aside>}
    </div>
  </div>;
}

/** One of Mavo's models: what it is, a test, and the agents that use it (each can be moved to
 *  another model). */
export function RoutePanel({ route, all, crews, onPick, onClose, onTest }: { route: Brain; all: Brain[]; crews: CrewInstance[]; onPick: (id: string) => void; onClose: () => void; onTest?: (route: Brain, connected: boolean) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [test, setTest] = useState<{ model: string; ok: boolean } | null>(null);
  const local = route.provider === "ollama";
  const users = crews.filter(c => usesModel(c) && (c.route_id === route.id || c.fallback_route_id === route.id) && c.status !== "draft");
  async function save(crew: CrewInstance, change: { route_id?: string; fallback_route_id?: string | null }) {
    const epoch = useAppStore.getState().workspaceEpoch;
    setBusy(crew.id); setError(null);
    try {
      const updated = await api.updateCrew(crew.id, change);
      if (useAppStore.getState().workspaceEpoch === epoch) useAppStore.getState().upsertCrew(updated);
    }
    catch (e) { setError(e instanceof Error ? e.message : "Could not move it."); }
    finally { setBusy(null); }
  }
  async function check() {
    setBusy("test"); setError(null); setTest(null);
    try { await api.testRoute(route.id); setTest({ model: route.model, ok: true }); onTest?.(route, true); }
    catch { setTest({ model: route.model, ok: false }); onTest?.(route, false); }
    finally { setBusy(null); }
  }
  const tested = test?.model === route.model ? test : null;
  const line = tested ? (tested.ok ? "It replied. Working." : "It didn't reply. Check it in Settings.")
    : route.connected === false ? (local ? "Ollama isn't running, or this model isn't installed." : "Can't be reached. Check its key in Settings.")
    : null;
  return <>
    <div className="panel-head"><span className="map-icon lg graph-route-icon" data-local={local} style={{ ...identityStyle(identityColor(`route:${route.id}`)), color: "var(--identity)", background: "color-mix(in srgb,var(--identity) 12%,transparent)" }}>{local ? <Cpu size={18} /> : <Cloud size={18} />}</span>
      <div className="min-w-0 flex-1"><h3>{route.name}</h3>
        <div className="graph-sub">{route.model} · {local ? "on this PC" : "cloud"}</div></div>
      <button className="btn-quiet !p-1.5" aria-label="Close" onClick={onClose}><X size={15} /></button></div>
    <div className="route-simple">
      {line && <p className="route-line" role="status" data-bad={!tested?.ok}>{line}</p>}
      <button className="btn-secondary justify-self-start" disabled={!!busy} onClick={() => void check()}>{busy === "test" ? "Testing…" : "Test"}</button>
      <section>
        <h4 className="graph-h">Used by {users.length}</h4>
        {!users.length && <p className="route-line">No agents yet.</p>}
        <ul>{users.map(c => <li key={c.id}>
          <button onClick={() => onPick(c.id)}>{c.name}{c.route_id !== route.id && <span className="route-fell">backup</span>}</button>
          {all.length > 1 && <select className="field !w-auto" aria-label={`Model for ${c.name}`} value={c.route_id ?? ""} disabled={!!busy} onChange={e => void save(c, { route_id: e.target.value })}>
            {all.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</select>}
          {all.find(b => b.id === c.route_id)?.provider === "ollama" && all.some(b => b.provider !== "ollama") && <select className="field !w-auto" aria-label={`Cloud fallback for ${c.name}`} title="If this PC's model fails, use…" value={c.fallback_route_id ?? ""} disabled={!!busy}
            onChange={e => void save(c, { fallback_route_id: e.target.value || null })}>
            <option value="">No backup</option>
            {all.filter(b => b.provider !== "ollama").map(b => <option key={b.id} value={b.id}>Backup: {b.name}</option>)}
          </select>}
        </li>)}</ul>
      </section>
      {error && <p role="alert" className="access-hint">{error}</p>}
    </div>
  </>;
}

/** A one-time task's panel: the same live card as in chat (steps, how it thought, Stop), and the
 *  way back to the chat it came from. */
function TaskPanel({ task, onClose, onDeleted }: { task: TaskOnMap; onClose: () => void; onDeleted: (id: string) => void }) {
  const open = () => {
    const store = useAppStore.getState();
    if (task.run.conversation_id) store.setActiveConversation(task.run.conversation_id);
    store.setPage("chat");
  };
  return <>
    <div className="panel-head"><span className="map-icon lg graph-task-icon"><ListChecks size={18} /></span>
      <div className="min-w-0 flex-1"><h3>{task.run.title.replace(/^build:\s*/i, "")}</h3>
        <div className="graph-sub">One-time task · {task.members.length ? `a team of ${task.members.length}` : "steps"} · {task.done} of {task.total} done</div></div>
      <button className="btn-quiet !p-1.5" aria-label="Close" onClick={onClose}><X size={15} /></button></div>
    <TaskRunCard run={task.run} onDeleted={onDeleted} />
    {task.run.conversation_id && <button className="btn-quiet self-start" onClick={open}><MessageCircle size={14} />Open its chat</button>}
  </>;
}
