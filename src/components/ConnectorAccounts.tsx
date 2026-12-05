import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, LoaderCircle, Rss } from "lucide-react";
import { api } from "../lib/api";
import type { ConnectorStatus } from "../types";
import { useAppStore } from "../store/app";
import { GitHubSignIn } from "./GitHubSignIn";
export { ConnectorPermissions, connectorLabels } from "./ConnectorPermissions";

export function ConnectorAccounts() {
  const [providers, setProviders] = useState<ConnectorStatus[]>([]);
  const [error, setError] = useState<string | null>(null);
  const active = useRef(true);
  const generation = useRef(0);
  const load = useCallback(async () => {
    const ticket = ++generation.current;
    try {
      const value = await api.connectors();
      if (active.current && ticket === generation.current) { setProviders(value); setError(null); }
    } catch (e) { if (active.current && ticket === generation.current) setError(String(e)); }
  }, []);
  useEffect(() => {
    active.current = true;
    void load();
    const timer = window.setInterval(() => void load(), 5000);
    return () => { active.current = false; generation.current++; window.clearInterval(timer); };
  }, [load]);
  return <>
    {providers.filter(p => p.provider === "github").map(provider => <GitHubSignIn key={provider.provider} provider={provider} onChanged={() => void load()} />)}
    {providers.filter(p => p.provider === "feeds").map(provider => <FeedAccount key={provider.provider} provider={provider} onChanged={() => void load()} />)}
    {error && <p role="alert" className="notice error-notice">{error}</p>}
  </>;
}

export function FeedAccount({ provider, onChanged }: { provider: ConnectorStatus; onChanged: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const [sources, setSources] = useState(provider.sources ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = JSON.stringify(provider.sources ?? []);
  useEffect(() => { setSources(JSON.parse(saved) as string[]); }, [saved]);
  async function save() {
    setBusy(true); setError(null);
    try { await api.connectFeeds(sources); setExpanded(false); onChanged(); useAppStore.getState().setCrew(await api.crew()); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not save feed access"); }
    finally { setBusy(false); }
  }
  // Mavo News: the person picks topics; each topic is all of its sources, never listed.
  const all = provider.available_sources ?? [];
  const topics = [...new Set(all.map(s => s.category ?? "Other"))];
  const inTopic = (topic: string) => all.filter(s => (s.category ?? "Other") === topic).map(s => s.id);
  const topicOn = (topic: string) => inTopic(topic).some(id => sources.includes(id));
  const chosen = topics.filter(t => inTopic(t).some(id => (provider.sources ?? []).includes(id)));
  return <section className="surface p-6" aria-label="Mavo News">
    <div className="flex items-center justify-between gap-4">
      <div className="flex items-center gap-3"><span className="crew-icon"><Rss size={18} /></span><div><h2 className="text-sm font-semibold">Mavo News</h2><p className="mt-1 text-xs text-zinc-500">Headlines your agents can read, from trusted sources.</p></div></div>
      <span className="badge">{provider.connected && chosen.length ? `${chosen.length} ${chosen.length === 1 ? "topic" : "topics"}` : "Off"}</span>
    </div>
    <button className="btn-secondary mt-4" disabled={busy} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>Choose topics<ChevronDown size={14} className={"transition-transform " + (expanded ? "rotate-180" : "")} /></button>
    {expanded && <div className="mt-4 space-y-4 border-t border-line pt-4">
      <div className="grid gap-x-6 gap-y-2.5 sm:grid-cols-2">{topics.map(topic => <label key={topic} className="flex items-center gap-3 text-[13px] text-zinc-300"><input type="checkbox" checked={topicOn(topic)} onChange={e => { const ids = inTopic(topic); setSources(e.target.checked ? [...new Set([...sources, ...ids])] : sources.filter(id => !ids.includes(id))); }} />{topic}</label>)}</div>
      <button className="btn-primary" disabled={busy} onClick={() => void save()}>{busy && <LoaderCircle size={13} className="animate-spin" />}Save</button>
    </div>}
    {error && <p role="alert" className="notice error-notice mt-3">{error}</p>}
  </section>;
}
