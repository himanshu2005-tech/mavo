import { Check, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";

export interface MemorySearch {
  level: string; status: "off" | "downloading" | "ready" | "failed"; progress: number;
  error: string | null; can_download: boolean; levels: { id: string; size_mb: number }[];
}

const NAMES: Record<string, [string, string]> = {
  off: ["Basic", "Finds facts by the names in them"],
  light: ["Light", "Quick, also finds what you meant"],
  balanced: ["Balanced", "Best for most people"],
  deep: ["Deep", "Most careful, uses more space"],
};

function size(mb: number) { return mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`; }

/** How hard agents look through what Mavo knows about the person. Picking one gets it ready on
 *  this computer, with its progress shown; it can be changed any time. */
export function MemoryEffort({ onStatus }: { onStatus?: (now: MemorySearch) => void } = {}) {
  const [now, setNow] = useState<MemorySearch | null>(null);
  useEffect(() => { if (now) onStatus?.(now); }, [now, onStatus]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true, timer = 0;
    const look = () => api.memorySearch().then(value => {
      if (!alive) return;
      setNow(value);
      if (value.status === "downloading") timer = window.setTimeout(look, 1500);
    }).catch(() => { if (alive) setError("Could not load memory settings."); });
    look();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [now?.status === "downloading" ? now.level : null]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function pick(level: string) {
    if (busy || level === now?.level) return;
    setBusy(true); setError(null);
    try { setNow(await api.setMemorySearch(level)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not change it."); }
    finally { setBusy(false); }
  }
  if (!now) return error ? <p className="knowledge-note">{error}</p> : null;
  const options = ["off", ...now.levels.map(l => l.id)];
  return <div className="memory-effort">
    <p className="memory-effort-title">Memory effort</p>
    <p className="memory-effort-note">How hard your agents look through what you've told Mavo. It all stays on this computer.</p>
    <div className="memory-effort-options" role="radiogroup" aria-label="Memory effort">
      {options.map(id => {
        const [name, hint] = NAMES[id] ?? [id, ""];
        const mb = now.levels.find(l => l.id === id)?.size_mb;
        const on = now.level === id;
        return <button key={id} type="button" role="radio" aria-checked={on} data-on={on || undefined}
          disabled={busy || (id !== "off" && !now.can_download)} onClick={() => void pick(id)}>
          <b>{name}{on && <Check size={12} />}</b><span>{hint}</span>{mb ? <small>{size(mb)} download</small> : <small>Nothing to download</small>}
        </button>;
      })}
    </div>
    {now.status === "downloading" && <p className="memory-effort-state" role="status"><LoaderCircle size={12} className="animate-spin" />Getting it ready… {now.progress}%</p>}
    {now.status === "failed" && <p className="memory-effort-state" data-tone="bad" role="alert">{now.error} <button type="button" className="toast-chip" onClick={() => { const level = now.level; setNow({ ...now, level: "" }); void pick(level); }}>Try again</button></p>}
    {!now.can_download && <p className="memory-effort-note">Light, Balanced and Deep need the free Ollama app open on this computer.</p>}
    {error && <p className="memory-effort-state" data-tone="bad" role="alert">{error}</p>}
  </div>;
}
