import { EmptyNote } from "../components/EmptyNote";
import { ArrowUp, Check, Mail, Pencil, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { Switch } from "../components/CrewSetupCard";
import { useEffect, useRef, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { saveFiles, openFile } from "../lib/savedFiles";
import type { FilePreview, MailLearning, MemoryFact, SavedFile } from "../types";

/** What Mavo knows about you and the files you keep with it. Every agent uses both: your
 *  LinkedIn on a form, your résumé on a job application. */
export function KnowledgePage() {
  const [facts, setFacts] = useState<MemoryFact[]>([]);
  const [files, setFiles] = useState<SavedFile[]>([]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const factSaving = useRef(false);
  const picker = useRef<HTMLInputElement>(null);
  const [mail, setMail] = useState<MailLearning | null>(null);
  const [learning, setLearning] = useState(false);
  const [over, setOver] = useState(false);
  useEffect(() => {
    let live = true;
    void Promise.all([api.memory(), api.files()]).then(([m, f]) => { if (live) { setFacts(m); setFiles(f); } }).catch(e => { if (live) setError(e instanceof Error ? e.message : "Could not load."); });
    api.mailLearning().then(m => { if (live) setMail(m); }).catch(() => undefined);
    return () => { live = false; };
  }, []);
  async function learnNow() {
    setLearning(true); setError(null);
    try { setMail(await api.learnFromMail()); setFacts(await api.memory()); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not learn from your mail."); }
    finally { setLearning(false); }
  }
  const toggleMail = (on: boolean) => run(async () => { setMail(await api.setMailLearning(on)); if (on) void learnNow(); });
  async function run(work: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "That did not work."); } finally { setBusy(false); }
  }
  async function add() {
    const submitted = text.trim();
    if (busy || factSaving.current || submitted.length < 2) return;
    factSaving.current = true;
    try { await run(async () => {
      setSaved(false); setFacts(await api.addMemory(submitted));
      setText(current => current.trim() === submitted ? "" : current); setSaved(true);
    }); } finally { factSaving.current = false; }
  }
  const save = () => run(async () => { if (!editing) return; setFacts(await api.editMemory(editing.id, editing.text.trim())); setEditing(null); });
  const forget = (id: string) => run(async () => setFacts(await api.forgetMemory(id)));
  const upload = (list: FileList | null) => run(async () => { if (list?.length) { await saveFiles(list); setFiles(await api.files()); } });
  const remove = (file: SavedFile) => run(async () => { if (!window.confirm(`Remove ${file.name}?`)) return; await api.deleteFile(file.id); setFiles(await api.files()); });
  // The setup answers ("My city is Hyderabad") read best as a little profile; everything else
  // stays a list, grouped by where Mavo learned it.
  const profile = facts.filter(f => f.source === "Setup" && PROFILE.test(f.text));
  const others = [...facts].reverse().filter(f => !profile.includes(f));
  const groups = others.reduce<[string, MemoryFact[]][]>((all, f) => {
    const group = all.find(([name]) => name === f.source);
    if (group) group[1].push(f); else all.push([f.source, [f]]);
    return all;
  }, []);
  const factProps = (fact: MemoryFact) => ({
    fact, busy, editing: editing?.id === fact.id ? editing.text : null,
    onEdit: () => setEditing({ id: fact.id, text: fact.text }), onChange: (t: string) => setEditing({ id: fact.id, text: t }),
    onSave: () => void save(), onCancel: () => setEditing(null), onForget: () => void forget(fact.id),
  });
  return <>
    <PageHeader eyebrow="Knowledge" title="Knowledge" description="What Mavo knows, and your files." />
    <div className="page-content kn">
      {error && <p role="alert" className="notice error-notice">{error}</p>}
      <section className="kn-section" aria-label="About you">
        <header className="kn-head"><h2>About you</h2><span key={facts.length} className="kn-count">{facts.length}</span></header>
        {profile.length > 0 && <div className="kn-profile">
          {profile.map((fact, n) => <Fact key={fact.id} {...factProps(fact)} tile index={n} />)}
        </div>}
        <form className="kn-add" data-filled={text.trim() ? "" : undefined} onSubmit={e => { e.preventDefault(); void add(); }}>
          <input placeholder="Tell Mavo something, e.g. My hobbies are cricket and building software" value={text} maxLength={400} onChange={e => {setText(e.target.value);setSaved(false);}} aria-label="Add something Mavo should know" />
          <button aria-label="Save fact" disabled={busy || text.trim().length < 2}>Save fact <ArrowUp size={15} /></button>
        </form>
        {saved && <p role="status" className="kn-saved">Saved to Knowledge.</p>}
        <div className="kn-hint" data-open={text.trim() ? "" : undefined}><p>Never passwords. Save logins in Mavo's browser.</p></div>
        {mail && <div className="kn-mail" data-busy={learning ? "" : undefined}>
          <span className="kn-mail-icon"><Mail size={15} /></span>
          <div className="kn-mail-text"><strong>Learn from my mail</strong>
            <small>{mail.error ?? (learning ? "Reading your mail…" : mail.on ? `${mail.learned} learned${mail.last ? ` · ${new Date(mail.last).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}` : ""}` : "People, places and work. Never passwords.")}</small></div>
          {mail.on && <button className="kn-refresh" aria-label="Learn now" disabled={learning} onClick={() => void learnNow()}><RefreshCw size={14} /></button>}
          <Switch on={mail.on} disabled={busy} onChange={on => void toggleMail(on)} />
        </div>}
        {groups.map(([source, list]) => <div key={source} className="kn-group">
          <h3>{source === "Setup" ? "From setup" : source}</h3>
          <ul>{list.map((fact, n) => <Fact key={fact.id} {...factProps(fact)} index={n} />)}</ul>
        </div>)}
        {!facts.length && <EmptyNote word="Blank slate." info="Facts about you (your name, your city, who people are to you) that every agent can use. Add one here, say it in the chat, or turn on Learn from my mail." />}
      </section>
      <section className="kn-section" aria-label="Files">
        <header className="kn-head"><h2>Files</h2><span key={files.length} className="kn-count">{files.length}</span></header>
        <div className="file-grid">
          <button type="button" className="file-drop" data-over={over ? "" : undefined} disabled={busy}
            onClick={() => picker.current?.click()}
            onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={e => { e.preventDefault(); setOver(false); void upload(e.dataTransfer.files); }}>
            <span className="file-drop-plus"><Plus size={20} /></span>
            <strong>{over ? "Drop it" : "Add a file"}</strong>
            <small>Résumé, certificates, PDFs</small>
          </button>
          {files.map((file, n) => <FileCard key={file.id} file={file} index={n + 1} busy={busy}
            onOpen={() => void openFile(file).catch(e => setError(e instanceof Error ? e.message : "Could not open it."))}
            onRemove={() => void remove(file)}
            onSaved={saved => setFiles(list => list.map(f => f.id === saved.id ? { ...f, ...saved } : f))} />)}
        </div>
        <input ref={picker} type="file" multiple hidden accept={ACCEPT} onChange={e => { void upload(e.target.files); e.target.value = ""; }} />
      </section>
    </div>
  </>;
}

const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.json,.png,.jpg,.jpeg";
const PROFILE = /^my (.+?) (?:is|are) (.+)$/i;
const SHORT: Record<string, string> = { "preferred way to be spoken to": "Tone", "working hours": "Hours", "preferred language": "Language" };

/** One thing Mavo knows: a profile tile (label over value) or a plain row; edit and forget
 *  show on hover, and editing turns it into a field in place. */
function Fact({ fact, tile, index, busy, editing, onEdit, onChange, onSave, onCancel, onForget }: {
  fact: MemoryFact; tile?: boolean; index: number; busy: boolean; editing: string | null;
  onEdit: () => void; onChange: (text: string) => void; onSave: () => void; onCancel: () => void; onForget: () => void;
}) {
  const Tag = tile ? "div" : "li";
  const match = tile ? PROFILE.exec(fact.text) : null;
  const label = match ? SHORT[match[1].toLowerCase()] ?? match[1][0].toUpperCase() + match[1].slice(1) : null;
  const style = { ["--i" as string]: index } as React.CSSProperties;
  if (editing !== null) return <Tag className={tile ? "kn-tile" : "kn-row"} style={style} data-editing="">
    <form className="kn-edit" onSubmit={e => { e.preventDefault(); onSave(); }}>
      <input autoFocus value={editing} maxLength={400} onChange={e => onChange(e.target.value)} onKeyDown={e => { if (e.key === "Escape") onCancel(); }} aria-label="Edit" />
      <button className="kn-act" aria-label="Save" disabled={busy || editing.trim().length < 2}><Check size={14} /></button>
      <button type="button" className="kn-act" aria-label="Cancel" onClick={onCancel}><X size={14} /></button>
    </form>
  </Tag>;
  return <Tag className={tile ? "kn-tile" : "kn-row"} style={style} data-name={label === "Name" ? "" : undefined}>
    {match ? <><span className="kn-label">{label}</span><span className="kn-value">{match[2]}</span></> : <p>{fact.text}</p>}
    <span className="kn-acts">
      <button className="kn-act" aria-label={`Edit ${fact.text}`} onClick={onEdit}><Pencil size={13} /></button>
      <button className="kn-act" aria-label={`Forget ${fact.text}`} disabled={busy} onClick={onForget}><Trash2 size={13} /></button>
    </span>
  </Tag>;
}

function size(bytes: number) {
  return bytes > 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** What a file is, in the person's words ("My résumé for software roles"): agents pick a file
 *  by this, not only by its name. Empty, it asks; written, it shows with a pencil to change. */
function FileAbout({ file, onSaved }: { file: SavedFile; onSaved: (file: SavedFile) => void }) {
  const [editing, setEditing] = useState(!file.about);
  const [text, setText] = useState(file.about ?? "");
  const [busy, setBusy] = useState(false);
  async function save() {
    if (busy || text.trim() === (file.about ?? "")) { if (file.about) setEditing(false); return; }
    setBusy(true);
    try { const saved = await api.describeFile(file.id, text.trim()); onSaved(saved); setEditing(!saved.about); }
    catch { /* stays as typed, to try again */ }
    finally { setBusy(false); }
  }
  if (!editing) return <p className="knowledge-about">{file.about}<button type="button" className="btn-quiet !px-1.5" aria-label={`Change what ${file.name} is`} onClick={() => setEditing(true)}><Pencil size={12} /></button></p>;
  return <input className="knowledge-about-input" value={text} maxLength={300} disabled={busy} aria-label={`What is ${file.name}?`}
    placeholder="What is this? e.g. My résumé for software roles" onChange={e => setText(e.target.value)}
    onBlur={() => void save()} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void save(); } if (e.key === "Escape") { setText(file.about ?? ""); if (file.about) setEditing(false); } }} />;
}

const KIND_NAMES: Record<string, string> = {
  "application/pdf": "PDF", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word",
  "text/plain": "Text", "text/markdown": "Notes", "text/csv": "Table", "application/json": "Data",
  "image/png": "Image", "image/jpeg": "Image",
};

function ago(iso: string) {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  return days < 1 ? "today" : days === 1 ? "yesterday" : days < 30 ? `${days} days ago` : new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" });
}

/** Previews already fetched, so a card does not ask again when the page comes back. */
const looks = new Map<string, FilePreview>();

/** The start of a text file, set like a small page: a table as rows and columns, data as code,
 *  anything else as lines of writing. */
function Paper({ text, table, code }: { text: string; table?: boolean; code?: boolean }) {
  if (table) {
    const rows = text.split("\n").slice(0, 9).map(line => line.split(",").slice(0, 4));
    return <span className="file-paper" data-table=""><table><tbody>{rows.map((cells, r) => <tr key={r}>{cells.map((cell, c) => r === 0 ? <th key={c}>{cell}</th> : <td key={c}>{cell}</td>)}</tr>)}</tbody></table></span>;
  }
  return <span className="file-paper" data-code={code ? "" : undefined}>{text}</span>;
}

/** A saved file as a card: what kind it is (a real thumbnail for an image), a peek at what is
 *  inside, what the person says it is, and quiet details; open, or remove, from the card. */
function FileCard({ file, index, busy, onOpen, onRemove, onSaved }: { file: SavedFile; index: number; busy: boolean; onOpen: () => void; onRemove: () => void; onSaved: (file: SavedFile) => void }) {
  const kind = KIND_NAMES[file.kind] ?? (file.name.split(".").pop() ?? "File").toUpperCase();
  const [look, setLook] = useState<FilePreview | null>(() => looks.get(file.id) ?? null);
  useEffect(() => {
    if (looks.has(file.id)) { setLook(looks.get(file.id)!); return; }
    let alive = true;
    api.filePreview(file.id).then(p => { looks.set(file.id, p); if (alive) setLook(p); }).catch(() => undefined);
    return () => { alive = false; };
  }, [file.id, file.added_at]);
  const length = file.words ? `${file.words.toLocaleString()} words` : null;
  return <article className="file-card" style={{ ["--i" as string]: index } as React.CSSProperties}>
    <button type="button" className="file-card-face" data-kind={kind} onClick={onOpen} aria-label={`Open ${file.name}`}>
      {look?.kind === "image" ? <img src={look.src} alt="" data-page={file.kind === "application/pdf" ? "" : undefined} />
        : look?.kind === "text" ? <Paper text={look.text} table={file.kind === "text/csv"} code={file.kind === "application/json"} />
        : file.peek ? <span className="file-card-peek">{file.peek}</span> : null}
      <span className="file-card-kind">{kind}</span>
    </button>
    <div className="file-card-body">
      <p className="file-card-name" title={file.name}>{file.name}</p>
      <FileAbout file={file} onSaved={onSaved} />
      <p className="file-card-meta">{[kind, length, size(file.size), ago(file.added_at)].filter(Boolean).join(" · ")}</p>
    </div>
    <button type="button" className="file-card-remove" aria-label={`Remove ${file.name}`} disabled={busy} onClick={onRemove}><Trash2 size={13} /></button>
  </article>;
}
