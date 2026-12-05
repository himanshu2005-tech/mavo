import { useEffect, useRef, useState } from "react";
import { FileText, LoaderCircle, Plus, X } from "lucide-react";
import { api } from "../lib/api";
import { saveFiles } from "../lib/savedFiles";
import type { SavedFile } from "../types";

const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.json,.png,.jpg,.jpeg";

/** Whether Mavo could read a file, in a word: a PDF with no text in it (a scan, a photo) is
 *  kept but cannot be read, and says so rather than looking saved and useful. */
export function readLine(file: SavedFile): string {
  if (/^image\//.test(file.kind)) return "Kept as a picture (agents can attach it, not read it)";
  if (!file.words) return "Couldn't read any text in it (a scan?). Kept, but agents can't read it";
  return `Read: ${file.words.toLocaleString()} words`;
}

/** Your files, in setup: a résumé, certificates, notes. Every agent can read them (and attach
 *  them to a form you allow); each one says whether Mavo could read it, and what it is. */
export function SetupFiles({ initial }: { initial?: SavedFile[] }) {
  const [files, setFiles] = useState<SavedFile[]>(initial ?? []);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!initial) void api.files().then(setFiles).catch(() => undefined); }, [initial]);
  async function add(list: FileList | null) {
    if (!list?.length) return;
    setBusy(true); setError(null);
    try { await saveFiles(list); setFiles(await api.files()); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not add that file."); }
    finally { setBusy(false); }
  }
  async function describe(file: SavedFile, about: string) {
    if (about.trim() === (file.about ?? "")) return;
    try { const saved = await api.describeFile(file.id, about.trim()); setFiles(list => list.map(f => f.id === saved.id ? { ...f, ...saved } : f)); } catch { /* kept as it was */ }
  }
  async function remove(file: SavedFile) {
    try { await api.deleteFile(file.id); setFiles(list => list.filter(f => f.id !== file.id)); } catch { /* still there */ }
  }
  return <section className="setup-files" aria-label="Your files">
    <h3>Your files <small>optional</small></h3>
    <p className="action-asks-note">A résumé, certificates, a timetable: every agent can read them, and attach them to a form where you allow it.</p>
    <button type="button" className="file-drop setup-file-drop" data-over={over ? "" : undefined} disabled={busy}
      onClick={() => picker.current?.click()}
      onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={e => { e.preventDefault(); setOver(false); void add(e.dataTransfer.files); }}>
      {busy ? <LoaderCircle size={16} className="animate-spin" /> : <Plus size={16} />}
      <strong>{busy ? "Reading…" : over ? "Drop it" : "Add files"}</strong><small>PDF, Word, text, images · up to 15 MB</small>
    </button>
    <input ref={picker} type="file" multiple hidden accept={ACCEPT} onChange={e => { void add(e.target.files); e.target.value = ""; }} />
    {files.length > 0 && <ul className="setup-file-list">{files.map(file => <li key={file.id} data-unread={!file.words && !/^image\//.test(file.kind) || undefined}>
      <FileText size={15} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="setup-file-name">{file.name}</p>
        <p className="setup-file-read">{readLine(file)}</p>
        <input className="knowledge-about-input" defaultValue={file.about ?? ""} maxLength={300} placeholder="What is it? (e.g. My résumé)" aria-label={`What is ${file.name}?`}
          onBlur={e => void describe(file, e.target.value)} onKeyDown={e => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
      </div>
      <button type="button" className="btn-quiet !p-1" aria-label={`Remove ${file.name}`} onClick={() => void remove(file)}><X size={14} /></button>
    </li>)}</ul>}
    {error && <p className="action-asks-note" role="alert">{error}</p>}
  </section>;
}
