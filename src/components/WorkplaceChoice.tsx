import { Check, FolderOpen, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";

/** Windows' own "Select folder" window; null when it was closed, or outside the desktop app. */
async function pickFolder(start?: string): Promise<string | null> {
  try {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const picked = await open({ directory: true, multiple: false, defaultPath: start, title: "Choose Mavo's workplace" });
    return typeof picked === "string" ? picked : null;
  } catch { return null; }
}

/** Where Mavo works on this computer: one folder, chosen with Windows' folder picker. New
 *  projects go there, and one-time agents read, write and run commands only inside it.
 *  In setup it is chosen (and saved on Finish); in Settings, saved as soon as it is picked. */
export function WorkplaceChoice({ value, onChange, save = false }: { value?: string; onChange?: (folder: string) => void; save?: boolean }) {
  const [now, setNow] = useState<{ folder: string | null; suggested: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const load = () => {
    setError(null);
    // An older Mavo running behind this screen has no workplace yet: say what fixes it.
    void api.workplace().then(setNow).catch(e => setError(e instanceof ApiError && e.status === 404
      ? "Mavo needs a restart for this step. Close Mavo (also from the tray) and open it again."
      : "Could not load your workplace."));
  };
  useEffect(load, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const folder = value || now?.folder || now?.suggested || "";
  useEffect(() => { if (now && !value) onChange?.(now.folder || now.suggested); }, [now]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function choose() {
    setError(null); setSaved(false);
    const picked = await pickFolder(folder);
    if (!picked) return;
    if (!save) { onChange?.(picked); return; }
    setBusy(true);
    try { setNow(await api.setWorkplace(picked)); onChange?.(picked); setSaved(true); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not use that folder."); }
    finally { setBusy(false); }
  }
  if (!now) return error
    ? <div className="workplace-error" role="alert"><p>{error}</p><button type="button" className="btn-secondary" onClick={load}>Try again</button></div>
    : <p className="knowledge-note"><LoaderCircle size={13} className="animate-spin" /></p>;
  const suggested = folder === now.suggested && !now.folder;
  return <div className="workplace">
    <div className="workplace-folder">
      <span className="workplace-icon"><FolderOpen size={20} /></span>
      <div className="workplace-path" key={folder}><b>{folder.split(/[\\/]/).filter(Boolean).pop() ?? folder}</b><small title={folder}>{folder}</small></div>
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => void choose()}>
        {busy ? <LoaderCircle size={14} className="animate-spin" /> : null}Choose folder…</button>
    </div>
    {suggested && <p className="workplace-note">Suggested. Keep it, or choose your own.</p>}
    {saved && <p className="workplace-note" role="status"><Check size={12} />Mavo works here now.</p>}
    <ul className="workplace-rules">
      <li>New projects are made here.</li>
      <li>One-time agents read, write and run commands only inside this folder.</li>
      <li>Deleting anything always asks you first.</li>
    </ul>
    {error && <p className="memory-effort-state" data-tone="bad" role="alert">{error}</p>}
  </div>;
}
