import { useEffect, useRef, useState } from "react";
import { ArrowUp, Check, ChevronLeft, LoaderCircle } from "lucide-react";
import { api } from "../lib/api";
import type { Conversation } from "../types";

/** A new agent's setup, as the backend sums it up (crew_planner.setup_summary). */
export interface SetupSummary {
  id: string; name: string; status: string; ready: boolean; questions: string[];
  job: string; reads: string[]; does: string[]; reminder?: boolean;
}
type Line = { who: "you" | "mavo"; text: string };

const CHAT_KEY = "mavo-overlay-chat";
const EXAMPLES = ["Remind me to drink water every 2 hours", "Watch my mail for anything important", "Tell me when the iPhone 17 gets cheap"];

/** The chat the desktop overlay talks in: one, kept, so a question asked here is answered here.
 *  It is a Mavo Core chat like any other and shows in the app's history. */
async function overlayChat(): Promise<Conversation> {
  let saved: string | null = null;
  try { saved = localStorage.getItem(CHAT_KEY); } catch { /* fine */ }
  if (saved) {
    const found = (await api.coreConversations().catch(() => [] as Conversation[])).find(c => c.id === saved);
    if (found) return found;
  }
  const chat = await api.createCoreConversation();
  try { localStorage.setItem(CHAT_KEY, chat.id); } catch { /* fine */ }
  return chat;
}

/** Make an agent from the desktop, without opening Mavo: say what it should do, answer Mavo's
 *  question (OK takes its suggestion), then Allow all and turn it on, or test it first. The
 *  card lists everything it will read and do; nothing is allowed until a button is pressed. */
export function QuickCreate({ onBack, onOpen, initial }: {
  onBack: () => void;
  /** Open this draft in Mavo, for its full setup. */
  onOpen: (crewId: string) => void;
  /** For tests and previews. */
  initial?: { lines?: Line[]; setup?: SetupSummary | null; done?: string | null };
}) {
  const [lines, setLines] = useState<Line[]>(initial?.lines ?? []);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"asking" | "on" | "test" | null>(null);
  const [setup, setSetup] = useState<SetupSummary | null>(initial?.setup ?? null);
  const [done, setDone] = useState<string | null>(initial?.done ?? null);
  // Mavo's open question, with or without a draft yet: OK answers it with Mavo's suggestion.
  const [question, setQuestion] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const chat = useRef<Conversation | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [lines, setup, done, busy]);
  useEffect(() => { field.current?.focus(); }, []);

  const asked = question ?? (setup && !setup.ready ? setup.questions[0] : null);
  async function send(message: string) {
    const said = message.trim();
    if (!said || busy) return;
    setBusy("asking"); setError(null); setText(""); setDone(null);
    setLines(l => [...l, { who: "you", text: said }]);
    try {
      chat.current = chat.current ?? await overlayChat();
      const result = await api.coordinatorTurn(said, chat.current.session_id ?? "main", undefined, crypto.randomUUID(), chat.current.id);
      setLines(l => [...l, { who: "mavo", text: result.reply || "Done." }]);
      const reply = (result.reply || "").trim();
      setQuestion(result.questions?.[0] ?? (reply.endsWith("?") ? reply : null));
      const draft = result.draft ?? result.crews?.find(c => c.status === "draft") ?? null;
      setSetup(draft ? await api.quickSetup(draft.id) : null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Mavo could not answer. Try again.");
      setText(said);
    } finally { setBusy(null); field.current?.focus(); }
  }
  async function turnOn(test: boolean) {
    if (!setup || busy) return;
    setBusy(test ? "test" : "on"); setError(null);
    try {
      const result = await api.quickSetupOn(setup.id, test);
      const testing = test && result.first_run?.status === "running";
      setDone(testing ? `Testing ${result.name}. Its result pops up here when it's done.` : `${result.name} is on.`);
      setSetup(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not turn it on."); }
    finally { setBusy(null); }
  }

  return <section className="surface orb-menu dmenu qc" aria-label="New agent">
    <header className="dmenu-head">
      <button className="dmenu-back" aria-label="Back" onClick={onBack}><ChevronLeft size={15} /></button>
      <span className="dmenu-title">New agent</span>
    </header>
    <div className="qc-log" aria-live="polite">
      {!lines.length && <div className="qc-hello">
        <p>Say what it should do. Mavo asks if it needs to, then you turn it on here.</p>
        <div className="qc-examples">{EXAMPLES.map(e => <button key={e} type="button" className="qc-chip" onClick={() => void send(e)}>{e}</button>)}</div>
      </div>}
      {lines.map((line, i) => <p key={i} className="qc-line" data-who={line.who}><b>{line.who === "you" ? "You" : "Mavo"}</b>{line.text}</p>)}
      {busy === "asking" && <p className="qc-line qc-wait" data-who="mavo"><b>Mavo</b><span>Thinking<i /><i /><i /></span></p>}
      {asked && !busy && <div className="qc-quick"><button type="button" className="qc-chip" onClick={() => void send("ok")}>OK</button><span>or type your answer</span></div>}
      {setup?.ready && <div className="qc-card" role="group" aria-label={`Set up ${setup.name}`}>
        <p className="qc-card-name">{setup.name}</p>
        <p className="qc-card-job">{setup.job}</p>
        {setup.reads.length > 0 && <><p className="qc-card-head">It will read</p><ul>{setup.reads.map(r => <li key={r}>{r}</li>)}</ul></>}
        {setup.does.length > 0 && <><p className="qc-card-head">It may do</p><ul>{setup.does.map(d => <li key={d}>{d}</li>)}</ul></>}
        <div className="qc-card-actions">
          <button type="button" className="qc-primary" disabled={!!busy} onClick={() => void turnOn(false)}>
            {busy === "on" ? <LoaderCircle size={13} className="animate-spin" aria-hidden="true" /> : <Check size={13} aria-hidden="true" />}{setup.reminder ? "Turn it on" : "Allow all and turn on"}</button>
          {!setup.reminder && <button type="button" className="qc-secondary" disabled={!!busy} onClick={() => void turnOn(true)}>{busy === "test" ? "Testing…" : "Test it first"}</button>}
          <button type="button" className="qc-link" onClick={() => onOpen(setup.id)}>Open in Mavo</button>
        </div>
      </div>}
      {done && <p className="qc-done" role="status"><Check size={14} aria-hidden="true" />{done}</p>}
      {error && <p className="qc-error" role="alert">{error}</p>}
      <div ref={end} />
    </div>
    <form className="qc-box" onSubmit={e => { e.preventDefault(); void send(text); }}>
      <textarea ref={field} rows={2} value={text} maxLength={2000} placeholder={asked ? "Your answer…" : "What should it do?"} aria-label="Tell Mavo what the agent should do"
        onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(text); } }} />
      <button type="submit" aria-label="Send" disabled={!text.trim() || !!busy}>{busy === "asking" ? <LoaderCircle size={14} className="animate-spin" /> : <ArrowUp size={14} />}</button>
    </form>
  </section>;
}
