import { useEffect, useState } from "react";
import { Check, ListPlus, LoaderCircle, MousePointerClick, X } from "lucide-react";
import { api, type ShowMeState } from "../lib/api";
import { useAppStore } from "../store/app";
import type { CrewInstance } from "../types";
import "../crew-members.css";

const short = (url: string) => { try { const u = new URL(url); return u.host + u.pathname + (u.search ? u.search : ""); } catch { return url; } };

/** Show me once: walk the site in Mavo's browser and mark the lists to read. They become the
 *  agent's route; every check after reads each of them in full. */
export function ShowMeHow({ crew, url }: { crew: Pick<CrewInstance, "id" | "name" | "status">; url: string }) {
  const [state, setState] = useState<ShowMeState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string[] | null>(null);

  // Already showing (the panel was reopened): pick it up again.
  useEffect(() => { let on = true; void api.showMeState(crew.id).then(s => { if (on) setState(s); }).catch(() => {}); return () => { on = false; }; }, [crew.id]);
  // Follow the page in front while showing.
  useEffect(() => {
    if (!state) return;
    const timer = window.setInterval(() => { void api.showMeState(crew.id).then(setState).catch(() => {}); }, 1500);
    return () => window.clearInterval(timer);
  }, [crew.id, state !== null]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    setBusy(true); setError(null);
    try { return await work(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); return undefined; }
    finally { setBusy(false); }
  }
  const start = () => run(async () => { setSaved(null); await api.showMeStart(crew.id, url.trim()); setState(await api.showMeState(crew.id)); });
  const mark = () => run(async () => setState(await api.showMeMark(crew.id)));
  const unmark = (u: string) => run(async () => setState(await api.showMeUnmark(crew.id, u)));
  const cancel = () => run(async () => { await api.showMeCancel(crew.id); setState(null); });
  const done = () => run(async () => {
    const result = await api.showMeDone(crew.id);
    setState(null); setSaved(result.titles.length ? result.titles : result.lists);
    if (crew.status !== "draft") useAppStore.getState().upsertCrew(await api.startCrew(crew.id));
  });

  if (!state) return <div className="show-me mt-4 border-t border-line pt-4">
    <p className="text-xs font-medium">Show me how</p>
    <p className="mt-1 text-xs leading-6 text-zinc-500">Walk the site once in Mavo’s browser and press <b>Read this list</b> on each list it should read (your jobs, your applications). Every check after reads those lists in full, page by page, without guessing its way there.</p>
    <button type="button" className="btn-secondary mt-3" disabled={busy || !url.startsWith("https://")} onClick={() => void start()}>
      {busy ? <LoaderCircle size={13} className="animate-spin" /> : <MousePointerClick size={13} />}Show me how
    </button>
    {saved && <p role="status" className="mt-3 text-xs leading-6 text-zinc-400">Saved. It will read: {saved.join(", ")}.</p>}
    {error && <p role="alert" className="notice error-notice mt-3">{error}</p>}
  </div>;

  return <div className="show-me mt-4 border-t border-line pt-4" aria-label={`Showing ${crew.name} the way`}>
    <p className="flex items-center gap-2 text-xs font-medium"><span className="show-me-dot" aria-hidden="true" />Showing Mavo the way</p>
    <p className="mt-1 text-xs leading-6 text-zinc-500">In Mavo’s browser, go to a list it should read, then press <b>Read this list</b>. Do it for each list, then <b>Done</b>.</p>
    <div className="mt-3 rounded-md bg-[var(--fill)] p-3 text-xs">
      <p className="text-zinc-500">Now showing</p>
      <p className="mt-1 truncate font-medium" title={state.current?.url}>{state.current ? (state.current.title || short(state.current.url)) : "No page open yet"}</p>
      {state.current && <p className="truncate text-zinc-500">{short(state.current.url)}</p>}
    </div>
    {state.marked.length > 0 && <ul className="mt-3 grid gap-1 text-xs" aria-label="Lists it will read">
      {state.marked.map(m => <li key={m.url} className="flex items-center gap-2">
        <Check size={12} className="text-[var(--good)]" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate" title={m.url}>{m.title || short(m.url)} <span className="text-zinc-500">· {short(m.url)}</span></span>
        <button type="button" className="btn-quiet" aria-label={`Do not read ${m.title || m.url}`} disabled={busy} onClick={() => void unmark(m.url)}><X size={12} /></button>
      </li>)}
    </ul>}
    <div className="mt-3 flex flex-wrap gap-2">
      <button type="button" className="btn-secondary" disabled={busy || !state.current} onClick={() => void mark()}><ListPlus size={13} />Read this list</button>
      <button type="button" className="btn-primary" disabled={busy || !state.marked.length} onClick={() => void done()}>{busy ? <LoaderCircle size={13} className="animate-spin" /> : <Check size={13} />}Done</button>
      <button type="button" className="btn-quiet" disabled={busy} onClick={() => void cancel()}>Cancel</button>
    </div>
    {error && <p role="alert" className="notice error-notice mt-3">{error}</p>}
  </div>;
}
