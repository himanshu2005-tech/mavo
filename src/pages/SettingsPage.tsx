import { LoaderCircle, Palette, Power, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { PageHeader } from "../components/PageHeader";
import { IconTile } from "../components/Studio";
import { CoreServiceCard } from "../components/CoreServiceCard";
import { DesktopAlertTest } from "../components/DesktopAlertTest";
import { PrivacyPolicyCard } from "../components/PrivacyPolicy";
import { MotionSettings } from "../components/MotionSettings";
import { ModelInput } from "../components/ModelInput";
import { api } from "../lib/api";
import type { ThemeChoice } from "../lib/theme";
import { useTheme } from "../components/ThemeProvider";
import { clearWorkspace, useAppStore } from "../store/app";
import { keyQuip, type KeyState } from "../lib/keyQuip";
import { MemoryEffort } from "../components/MemoryEffort";
import { VoiceChoice } from "../components/VoiceChoice";
import { WorkplaceChoice } from "../components/WorkplaceChoice";
import { ModelRoles } from "../components/ModelRoles";
import { ActionAsks } from "../components/ActionAsks";
import { TelegramCard } from "../components/TelegramCard";
import type { ModelRoute, ModelRouteInput, ProviderId } from "../types";
import { KEYLESS } from "../types";

const providerNames: Record<ProviderId, string> = { ollama: "Ollama", openai: "OpenAI", anthropic: "Anthropic Claude", openrouter: "OpenRouter", airouter: "AIRouter" };

const THEMES: { id: ThemeChoice; label: string }[] = [{ id: "auto", label: "Match Windows" }, { id: "light", label: "Light" }, { id: "dark", label: "Dark" }];

/** How the person hears from their agents: Mavo holds routine reports and sends one summary
 *  every so often; questions, alerts and timed plans still come at once. */
function MavoSummary(){
  const [value,setValue]=useState<{digest_minutes:number;enabled:boolean}|null>(null),[error,setError]=useState<string|null>(null);
  useEffect(()=>{let live=true;void api.attention().then(v=>{if(live)setValue(v);}).catch(e=>{if(live)setError(String(e));});return()=>{live=false;};},[]);
  async function save(change:{digest_minutes?:number;enabled?:boolean}){setError(null);try{setValue(await api.saveAttention(change));}catch(e){setError(String(e));}}
  if(!value)return error?<section className="list-card p-5 text-xs text-rose-300">{error}</section>:null;
  return <section className="list-card p-5"><label className="text-sm" htmlFor="mavo-summary">Hear from your agents through Mavo</label>
    <p className="text-xs text-zinc-500 my-2">Routine reports wait and come as one message from Mavo. Questions, approvals, failures, mail alerts and plans at a set time still reach you at once.</p>
    <div className="flex items-center gap-3"><label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={value.enabled} onChange={e=>void save({enabled:e.target.checked})}/>Send a summary</label>
    <select id="mavo-summary" className="field !w-auto" disabled={!value.enabled} value={value.digest_minutes} onChange={e=>void save({digest_minutes:Number(e.target.value)})}>
      {[15,30,60,120,240].map(m=><option key={m} value={m}>{m<60?`every ${m} min`:`every ${m/60} h`}</option>)}
      {![15,30,60,120,240].includes(value.digest_minutes)&&<option value={value.digest_minutes}>every {value.digest_minutes} min</option>}
    </select></div>
    {error&&<p role="alert" className="mt-2 text-xs text-rose-300">{error}</p>}
  </section>;
}

/** How Mavo looks: light or dark, or following Windows. */
function Appearance() {
  const { theme, setTheme } = useTheme();
  return <div className="list-card">
    <div className="list-row">
      <IconTile icon={Palette} hue={322} />
      <div className="min-w-0 flex-1"><p className="text-[14px] text-zinc-50">Appearance</p><p className="text-[12px] text-zinc-500">Light, dark, or follow Windows.</p></div>
      <div className="segmented" role="group" aria-label="Appearance">{THEMES.map(t => <button key={t.id} type="button" aria-pressed={theme === t.id} onClick={() => setTheme(t.id)}>{t.label}</button>)}</div>
    </div>
  </div>;
}

/** Keep Crew working after a restart: Mavo starts when you sign in to Windows. */
function StartWithWindows() {
  const [state, setState] = useState<{ supported: boolean; enabled: boolean; mode: "app" | "development" | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { let active = true; api.autostart().then(s => { if (active) setState(s); }).catch(() => { if (active) setState(null); }); return () => { active = false; }; }, []);
  if (!state) return null;
  async function change() {
    if (!state) return;
    setBusy(true); setError(null);
    try { setState(await api.setAutostart(!state.enabled)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not change that."); }
    finally { setBusy(false); }
  }
  const hint = !state.supported ? "Not available in this copy of Mavo."
    : state.enabled ? (state.mode === "development" ? "On. After a restart, the assistant service and Mavo start by themselves; give it a minute or two." : "On. Your Crew keep working after a restart.")
    : "Off. After a restart, Crew wait until you open Mavo.";
  return <div className="list-card"><div className="list-row">
    <IconTile icon={Power} hue={158} />
    <div className="min-w-0 flex-1"><p className="text-[14px] text-zinc-50">Start Mavo when I sign in to Windows</p><p className="text-[12px] text-zinc-500">{hint}</p></div>
    <button type="button" role="switch" aria-checked={state.enabled} aria-label="Start with Windows" disabled={busy || !state.supported} className="resource-switch" onClick={() => void change()}><span /></button>
  </div>{error && <p role="alert" className="notice error-notice m-3">{error}</p>}</div>;
}

/** Start fresh: every agent and draft deleted, one by one, as each one's own Delete does (it is
 *  stopped, its waiting work cancelled, its helpers removed). Asks first; cannot be undone. */
export function DeleteAllAgents() {
  const crews = useAppStore(s => s.crew);
  const drafts = useAppStore(s => s.setupDrafts);
  const all = [...crews, ...drafts.filter(d => !crews.some(c => c.id === d.id))];
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!all.length) return null;
  async function remove() {
    setError(null);
    const failed: string[] = [];
    for (const crew of all) {
      setBusy(crew.name);
      try { await api.deleteCrew(crew.id); } catch { failed.push(crew.name); }
    }
    try { useAppStore.getState().setCrew(await api.crew()); } catch { /* the list refreshes on its own */ }
    useAppStore.setState({ setupDrafts: [] } as never);
    try { localStorage.removeItem("mavo-room"); } catch { /* fine */ }
    setBusy(null); setAsking(false);
    if (failed.length) setError(`Could not delete: ${failed.join(", ")}. Try again.`);
  }
  const live = all.filter(c => c.status !== "draft").length, setting = all.length - live;
  const what = [live ? `${live} agent${live === 1 ? "" : "s"}` : "", setting ? `${setting} draft${setting === 1 ? "" : "s"}` : ""].filter(Boolean).join(" and ");
  return <div className="list-card"><div className="list-row">
    <IconTile icon={Trash2} hue={350} />
    <div className="min-w-0 flex-1"><p className="text-[14px] text-zinc-50">Delete all agents</p>
      <p className="text-[12px] text-zinc-500">{asking ? `Delete ${what}, with their history and reports? This can't be undone.` : `Start fresh: removes ${what}.`}</p></div>
    {asking ? <div className="flex gap-2">
      <button type="button" className="btn-secondary" disabled={!!busy} onClick={() => setAsking(false)}>Cancel</button>
      <button type="button" className="btn-primary btn-danger" disabled={!!busy} onClick={() => void remove()}>{busy ? <><LoaderCircle size={13} className="animate-spin" />Deleting {busy}…</> : "Delete all"}</button>
    </div> : <button type="button" className="btn-secondary" onClick={() => setAsking(true)}>Delete all…</button>}
  </div>{error && <p role="alert" className="notice error-notice m-3">{error}</p>}</div>;
}

/** Start over: every agent stopped, every connection and action permission revoked, everything
 *  deleted (agents, chats, memory, files, model keys, the memory models Mavo downloaded, voice
 *  settings), then setup from its first step. Typed to confirm. */
export function StartOver() {
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [left] = useState<string[] | null>(null);  // said in setup now (it reloads)
  async function go() {
    setBusy(true); setError(null);
    try {
      const done = await api.startOver(typed);
      clearWorkspace();
      try { localStorage.removeItem("mavo-room"); } catch { /* fine */ }
      // Straight back to setup's first step; anything to finish outside Mavo is said there.
      try { sessionStorage.setItem("mavo-start-over-left", JSON.stringify(done.left)); } catch { /* fine */ }
      window.location.reload();
    } catch (e) { setError(e instanceof Error ? e.message : "Could not start over."); }
    finally { setBusy(false); }
  }
  return <div className="list-card"><div className="list-row">
    <IconTile icon={RotateCcw} hue={350} />
    <div className="min-w-0 flex-1"><p className="text-[14px] text-zinc-50">Start over</p>
      <p className="text-[12px] text-zinc-500">{left ? "Done. One more step, outside Mavo:" : asking ? "Stops every agent, revokes Google, GitHub, Mavo News, Telegram and website access and every action permission, and deletes every agent, chat, fact, file, model and key, including downloaded memory models and voice settings. You go through setup again. This can't be undone." : "Revoke every action and connection, delete every model and everything else, and set Mavo up again."}</p>
      {left && <ul className="mt-1 text-[12px] text-zinc-400">{left.map(line => <li key={line}>{line}</li>)}</ul>}</div>
    {left ? <button type="button" className="btn-primary" onClick={() => window.location.reload()}>Set up again</button>
      : asking ? <div className="flex flex-wrap items-center gap-2">
        <input className="form-control !mt-0 !w-36" value={typed} onChange={e => setTyped(e.target.value)} placeholder='Type "start over"' aria-label='Type "start over" to confirm' autoFocus />
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => { setAsking(false); setTyped(""); }}>Cancel</button>
        <button type="button" className="btn-primary btn-danger" disabled={busy || typed.trim().toLowerCase() !== "start over"} onClick={() => void go()}>{busy ? <><LoaderCircle size={13} className="animate-spin" />Removing…</> : "Start over"}</button>
      </div> : <button type="button" className="btn-secondary" onClick={() => setAsking(true)}>Start over…</button>}
  </div>{error && <p role="alert" className="notice error-notice m-3">{error}</p>}</div>;
}

export function SettingsPage() {
  return <>
    <PageHeader eyebrow="Settings" title="Settings" description="Models, look and startup." />
    <div className="page-content settings-bento">
      <Models />
      <div className="list-card p-4"><MemoryEffort /></div>
      <div className="list-card p-4"><VoiceChoice full /></div>
      <div className="list-card p-4"><p className="memory-effort-title">Workplace</p><WorkplaceChoice save /></div>
      <Appearance />
      <MotionSettings />
      <StartWithWindows />
      <DesktopAlertTest />
      {/* Sign-in to Mavo Core, the Core service card and the Mavo summary are kept in the code
          for later, not shown: chat runs on the person's own model. */}
      <TelegramCard />
      <PrivacyPolicyCard />
      <DeleteAllAgents />
      <StartOver />
    </div>
  </>;
}

/** The models agents think with: a plain list, Add, and a test per row. */
function Models() {
  const routes = useAppStore((state) => state.routes);
  const [form, setForm] = useState<ModelRoute | "new" | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, { ok: boolean; text: string }>>({});

  async function test(route: ModelRoute) {
    setBusyId(route.id);
    setTests((previous) => { const next = { ...previous }; delete next[route.id]; return next; });
    try { const result = await api.testRoute(route.id); setTests((previous) => ({ ...previous, [route.id]: { ok: true, text: `Works · ${(result.latency_ms / 1000).toFixed(1)}s` } })); }
    catch (reason) { setTests((previous) => ({ ...previous, [route.id]: { ok: false, text: reason instanceof Error ? reason.message : "Didn't reply" } })); }
    finally { setBusyId(null); }
  }

  async function remove(route: ModelRoute) {
    if (!window.confirm(`Remove ${route.name}?`)) return;
    setBusyId(route.id); setError(null);
    try { await api.deleteRoute(route.id); useAppStore.getState().removeRoute(route.id); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not remove it."); }
    finally { setBusyId(null); }
  }

  return <section className="models" aria-label="Models">
    <div className="models-head"><h2>Models</h2></div>
    {/* The two jobs, each with its own picker and Add: all most people ever need here. */}
    <ModelRoles routes={routes} />
    <ActionAsks />
    {/* Every saved connection, to test, fix a key or remove: folded away until wanted. */}
    {routes.length > 0 && <details className="models-manage">
    <summary>Manage models <span>{routes.length}</span></summary>
    {form !== null && form !== "new" && <RouteForm key={form.id} existing={form} onClose={() => setForm(null)} />}
    <ul>{routes.map((route) => <li key={route.id} className="model-row">
      <i data-ok={route.has_credential} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p>{route.name}</p>
        <small>{providerNames[route.provider]} · {route.model}{!route.has_credential && " · key missing"}</small>
        {tests[route.id] && <small role="status" data-ok={tests[route.id].ok} className="model-test">{tests[route.id].text}</small>}
      </div>
      <button className="btn-quiet" disabled={busyId !== null || !route.has_credential} onClick={() => void test(route)}>{busyId === route.id ? <LoaderCircle size={13} className="animate-spin" /> : "Test"}</button>
      <button className="btn-quiet" aria-label={`Edit ${route.name}`} onClick={() => setForm(route)}>Edit</button>
      <button className="btn-quiet !px-2" aria-label={`Delete ${route.name}`} disabled={busyId === route.id} onClick={() => void remove(route)}><Trash2 size={13} /></button>
    </li>)}</ul>
    </details>}
    {error && <p role="alert" className="notice error-notice">{error}</p>}
    <p className="models-note">Your keys stay on this computer, locked by Windows.</p>
  </section>;
}

/** What a key is, said where it is asked for: what it unlocks, where to get it, where Mavo keeps
 *  it, and who pays. Keys are kept encrypted for this Windows account (backend credentials.py). */
const KEY_SOURCE: Record<ProviderId, string> = {
  ollama: "",
  openai: "your OpenAI account, under API keys",
  anthropic: "the Anthropic Console, under API keys",
  openrouter: "your OpenRouter account, under Keys",
  airouter: "your AIRouter account",
};
export function keyHelp(provider: ProviderId): string {
  if (provider === "ollama") return "Ollama runs the model on this PC, so you need no key and nothing leaves your computer. Install Ollama and download the model first.";
  const name = providerNames[provider];
  return `A key is like a password from ${name} that lets Mavo use its AI. Get one from ${KEY_SOURCE[provider]}. Mavo keeps it locked on this PC and only sends it to ${name}. ${name} bills you for what you use.`;
}

export function RouteForm({ existing, onClose, onSaved, hint }: { existing: ModelRoute | null; onClose: () => void; onSaved?: (route: ModelRoute) => void; hint?: string }) {
  const status = useAppStore((state) => state.status);
  const saved = useAppStore((state) => state.routes);
  // A new model starts at the provider already used (most people have one), whose key is kept.
  const usual = saved.slice().reverse().find(r => r.has_credential)?.provider;
  const [form, setForm] = useState<ModelRouteInput>({ name: existing?.name ?? "", provider: existing?.provider ?? usual ?? "openai", model: existing?.model ?? "", api_key: "", step_model: existing?.step_model ?? "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const provider = status?.providers.find((item) => item.id === form.provider);
  const needsKey = !KEYLESS.includes(form.provider);
  // A provider whose key is already saved needs none: it is used again.
  const keySaved = !existing && saved.some(r => r.provider === form.provider && r.has_credential);
  const keyRequired = needsKey && !keySaved && (!existing || existing.provider !== form.provider);
  // A little personality where people trip over a key (lib/keyQuip).
  const keyState = useRef<KeyState>({ typed: 0, pasted: false });
  const [keyQuipText, setKeyQuip] = useState<string | null>(null);
  function keyChanged(value: string, how: string) {
    const next = keyQuip(value, how, keyState.current);
    keyState.current = next.state;
    setForm(f => ({ ...f, api_key: next.clean }));
    setKeyQuip(next.quip);
  }

  // The service's own model list, read with the key as it is typed (or the saved one), so
  // the model is picked from a list rather than typed from memory.
  const [listed, setListed] = useState<{ provider: ProviderId; models: string[] } | null>(null);
  const [listing, setListing] = useState<{ busy: boolean; note: string | null }>({ busy: false, note: null });
  const typedKey = form.api_key?.trim() ?? "";
  const canList = !needsKey || keySaved || (!!existing && existing.provider === form.provider) || typedKey.length >= 20;
  useEffect(() => {
    if (!canList) { setListing({ busy: false, note: null }); return; }
    let live = true;
    const wait = window.setTimeout(() => {
      setListing({ busy: true, note: null });
      api.providerModels(form.provider, typedKey.length >= 20 ? typedKey : undefined)
        .then(list => { if (!live) return; setListed({ provider: form.provider, models: list.map(m => m.name) }); setListing({ busy: false, note: list.length ? null : "This service listed no models. You can type one." }); })
        .catch(e => { if (live) setListing({ busy: false, note: e instanceof Error ? e.message : "Couldn't load the models." }); });
    }, typedKey ? 500 : 0);
    return () => { live = false; window.clearTimeout(wait); };
  }, [form.provider, typedKey, canList]);
  const options = listed?.provider === form.provider && listed.models.length ? listed.models : provider?.models.map(model => model.name) ?? [];
  const modelHint = listing.busy ? "Loading models…" : options.length ? "Choose a model" : needsKey && !canList ? "Add your key to see the models" : hint ?? "e.g. gpt-5-mini";

  function changeProvider(value: ProviderId) {
    const next = status?.providers.find((item) => item.id === value);
    setForm({ ...form, provider: value, model: next?.default_model ?? next?.models[0]?.name ?? "", api_key: "" });
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setSaving(true); setError(null);
    try {
      const payload = { ...form, name: form.name.trim() || form.model.trim() };
      if (!payload.api_key) delete payload.api_key;
      // Only an existing cloud connection, on the same provider, has a model for simple steps.
      if (!existing || !needsKey || existing.provider !== form.provider) delete payload.step_model;
      const route = existing ? await api.updateRoute(existing.id, payload) : await api.createRoute(payload);
      useAppStore.getState().upsertRoute(route);
      onSaved?.(route);
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save it.");
    } finally { setSaving(false); }
  }

  return <form onSubmit={submit} className="model-form">
    <label>AI service<select aria-label="AI service" value={form.provider} onChange={(event) => changeProvider(event.target.value as ProviderId)} className="form-control">{Object.entries(providerNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
    {needsKey && <label>Key<input type="password" autoComplete="off" value={form.api_key} onChange={(event) => keyChanged(event.target.value, (event.nativeEvent as InputEvent).inputType ?? "")} onPaste={() => { keyState.current = { ...keyState.current, pasted: true }; }} placeholder={keySaved ? `Uses your saved ${providerNames[form.provider]} key` : keyRequired ? `Your ${providerNames[form.provider]} key` : "Leave blank to keep the saved key"} className="form-control" required={keyRequired} minLength={8} />
      {keyQuipText && <span className="key-quip" role="status">{keyQuipText}</span>}
      <span className="key-help">{keyHelp(form.provider)}</span></label>}
    {!needsKey && <p className="key-help">{keyHelp(form.provider)}</p>}
    <label>Model<ModelInput value={form.model} onValueChange={model => setForm({ ...form, model })} options={options} placeholder={modelHint} className="form-control" required />
      {(listing.busy || listing.note || (listed?.provider === form.provider && listed.models.length > 0)) && <span className="model-list-note" role="status" data-error={!!listing.note && !listing.busy || undefined}>
        {listing.busy ? <><LoaderCircle size={12} className="animate-spin" />Loading {providerNames[form.provider]}'s models…</> : listing.note ?? `${options.length} model${options.length === 1 ? "" : "s"} from ${providerNames[form.provider]}${options.length > 8 ? ". Type to search." : "."}`}</span>}</label>
    {existing && needsKey && existing.provider === form.provider && <label>Cheaper model for easy steps <span className="text-zinc-500">(optional)</span><ModelInput value={form.step_model ?? ""} onValueChange={step_model => setForm({ ...form, step_model })} options={provider?.models.map(model=>model.name)??[]} placeholder="Off: every step uses the model above" className="form-control" />
      <span className="text-[11px] leading-5 text-zinc-500">Used for simple steps, like reading the next page. Planning, changes and the final report still use the model above.</span></label>}
    {error && <p role="alert" className="notice error-notice">{error}</p>}
    <div className="model-form-actions"><button type="button" onClick={onClose} className="btn-quiet">Cancel</button><button disabled={saving || !form.model.trim() || (keyRequired && !form.api_key)} className="btn-primary">{saving ? "Saving…" : existing ? "Save" : "Add model"}</button></div>
  </form>;
}
