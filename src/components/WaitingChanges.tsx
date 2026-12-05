import { Check, LoaderCircle, X } from "lucide-react";
import { actionName } from "../lib/plainWords";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { ActionRequest, RunApproval } from "../types";
import { titles as actionTitles } from "./GoogleActionsPanel";
import { MailCard, letterOf, type MailLetter } from "./MailCard";

/** A change waiting for the person's OK, as it is answered: a held command or script (run by its
 *  fingerprint, so only what was shown can run) or another change (approved as it is). */
export interface Waiting { id: string; title: string; mail?: MailLetter; detail?: string; reason?: string | null; run?: RunApproval; choices?: { say: string; go: boolean }[] }

const RUNS = new Set(["terminal.run", "project.run"]);

export function waitingOf(runs: RunApproval[], actions: ActionRequest[], keep: (crewId: string | null, id: string) => boolean): Waiting[] {
  const held = runs.filter(r => keep(r.crew_id, r.id)).map(r => ({
    id: r.id, run: r, reason: r.reason ?? r.error ?? null,
    title: r.kind === "command" ? "Run a command" : `Run ${r.script || r.file || "a script"}${r.project ? ` in ${r.project}` : ""}`,
    detail: r.kind === "command" ? r.command : undefined,
  }));
  const ids = new Set(held.map(h => h.id));
  const others = actions.filter(a => a.status === "pending" && !ids.has(a.id) && !RUNS.has(a.operation) && keep(a.crew_id, a.id)).map(a => ({
    id: a.id, title: actionName(a.operation), detail: a.target_summary ?? undefined,
    mail: letterOf(a.operation, a.arguments) ?? undefined,
    choices: a.choices?.filter(c => c.say?.trim()),
  }));
  return [...held, ...others];
}

/** The changes waiting for the person, loaded fresh; `keep` picks which. */
function useWaiting(keep: (crewId: string | null, id: string) => boolean, key: string) {
  const [items, setItems] = useState<Waiting[] | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    // Not loading is not "nothing waits": an alert said "Already answered" when Mavo was busy.
    Promise.all([api.runApprovals(), api.actions()])
      .then(([runs, actions]) => { setFailed(false); setItems(waitingOf(runs, actions, keep)); })
      .catch(() => setFailed(true));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => { load(); }, [load]);
  return { items, load, failed };
}

type Phase = "choose" | "tell" | "sending" | "doing" | "done" | "failed" | "declined";
/** yes: approve as written. say: a no that tells the agent this. Neither: open the text box. */
type Option = { key: string; label: string; yes: boolean; trust?: boolean; say?: string };

/** The choices for one waiting change, numbered (1, 2, 3 on the keyboard), as a coding assistant
 *  asks: the answers the agent itself expects (written by its planner), then always a box to say
 *  something else. Only when it gave none: yes, or no and say what instead. A script adds
 *  trusting its project, which only Mavo can offer. */
export function optionsFor(item: Waiting): Option[] {
  const script = !!item.run && item.run.kind !== "command";
  const given = item.run ? [] : (item.choices ?? []);
  const picked: Omit<Option, "key">[] = given.some(c => c.go)
    ? [...given.map(c => c.go ? { label: c.say, yes: true } : { label: c.say, yes: false, say: c.say }),
       { label: "Something else…", yes: false }]
    : [
        { label: item.run ? "Yes, run it" : "Yes, do it", yes: true },
        ...(script ? [{ label: "Yes, and trust this project from now on", yes: true, trust: true }] : []),
        ...given.map(c => ({ label: c.say, yes: false, say: c.say })),
        { label: given.length ? "Something else…" : "No, and tell it what to do instead", yes: false },
      ];
  return picked.slice(0, 9).map((o, n) => ({ ...o, key: String(n + 1) }));
}

const FINISHED = new Set(["completed", "previewed"]);
const STOPPED = new Set(["failed", "rejected", "blocked", "cancelled", "unknown"]);

/** One waiting change, answered in place: the choices, a box for what to do instead, and then
 *  what happened (doing it, done, or why not), so the person sees it carried out. */
export function WaitingRow({ item, onDone }: { item: Waiting; onDone: () => void }) {
  const [phase, setPhase] = useState<Phase>("choose");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState<string | null>(null);
  const options = optionsFor(item);
  const canRun = !item.run || (!!item.run.sha256 && !item.run.changed && !item.run.error);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.focus({ preventScroll: true }); }, []);

  // After a yes: follow it until it is done or stopped, then close (a moment later, seen).
  useEffect(() => {
    if (phase !== "doing") return;
    let alive = true, tries = 0;
    const look = () => api.actions().then(list => {
      if (!alive) return;
      const row = list.find(a => a.id === item.id);
      if (row && FINISHED.has(row.status)) { setPhase("done"); window.setTimeout(onDone, 1600); return; }
      if (row && STOPPED.has(row.status)) { setOutcome(row.error || "It stopped."); setPhase("failed"); return; }
      if (++tries < 60) window.setTimeout(look, 1000); else { setPhase("done"); window.setTimeout(onDone, 1600); }
    }).catch(() => { if (alive && ++tries < 60) window.setTimeout(look, 1500); });
    look();
    return () => { alive = false; };
  }, [phase, item.id, onDone]);

  async function choose(option: Option) {
    if (phase !== "choose") return;
    if (!option.yes && option.say) { void decline(option.say); return; }
    if (!option.yes) { setPhase("tell"); return; }
    if (!canRun) return;
    setPhase("sending"); setError(null);
    try {
      if (item.run) await api.approveRun(item.id, item.run.sha256 ?? "", !!option.trust);
      else await api.approveChange(item.id);
      setPhase("doing");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not send your answer."); setPhase("choose"); }
  }
  async function decline(said = note) {
    const typed = said === note;
    setNote(said); setPhase("sending"); setError(null);
    try { await api.rejectAction(item.id, said); setPhase("declined"); window.setTimeout(onDone, 1400); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not send your answer."); setPhase(typed ? "tell" : "choose"); }
  }
  function keys(e: React.KeyboardEvent) {
    if (phase !== "choose" || (e.target as HTMLElement).tagName === "TEXTAREA") return;
    const picked = options.find(o => o.key === e.key);
    if (picked) { e.preventDefault(); void choose(picked); }
  }

  return <div className="waiting-row decision" ref={box} tabIndex={-1} onKeyDown={keys}>
    {item.mail
      ? <MailCard letter={item.mail} state={phase === "done" ? "sent" : phase === "failed" ? "failed" : phase === "declined" ? "declined" : phase === "doing" ? "sending" : "waiting"} />
      : <><p className="waiting-title">{item.title}</p>
        {item.detail && <pre className="waiting-detail">{item.detail}</pre>}</>}
    {item.reason && <p className="waiting-reason">{item.reason}</p>}
    {error && <p role="alert" className="waiting-error">{error}</p>}
    {(phase === "choose" || phase === "sending") && <ol className="decision-options" aria-label="Your answer">
      {options.map(o => <li key={o.key}>
        <button type="button" disabled={phase === "sending" || (o.yes && !canRun)} data-yes={o.yes || undefined} onClick={() => void choose(o)}>
          <kbd>{o.key}</kbd><span>{o.label}</span>{phase === "sending" && o.yes && <LoaderCircle size={12} className="animate-spin" />}
        </button>
      </li>)}
    </ol>}
    {phase === "tell" && <form className="decision-tell" onSubmit={e => { e.preventDefault(); void decline(); }}>
      <label htmlFor={`tell-${item.id}`}>What should it do instead? (optional)</label>
      <textarea id={`tell-${item.id}`} autoFocus rows={2} maxLength={1000} value={note} placeholder="e.g. Make it 45 minutes, after lunch"
        onChange={e => setNote(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void decline(); } if (e.key === "Escape") setPhase("choose"); }} />
      <div className="decision-tell-buttons">
        <button type="submit" className="btn-primary !py-1.5">{note.trim() ? "Send and decline" : "Decline"}</button>
        <button type="button" className="btn-quiet !py-1.5" onClick={() => setPhase("choose")}>Back</button>
      </div>
    </form>}
    {phase === "doing" && <p className="decision-state" role="status"><LoaderCircle size={13} className="animate-spin" />Doing it now…</p>}
    {phase === "done" && <p className="decision-state" data-tone="good" role="status"><Check size={13} />Done</p>}
    {phase === "failed" && <p className="decision-state" data-tone="bad" role="alert"><X size={13} />Couldn't do it: {outcome}</p>}
    {phase === "declined" && <p className="decision-state" role="status"><Check size={13} />{note.trim() ? "Sent. It will plan again with what you said." : "Declined. Nothing was done."}</p>}
  </div>;
}

/** In the agent's window: everything it waits on you for, each answered right there. */
export function WaitingChanges({ crewId, onAnswered }: { crewId: string; onAnswered?: () => void }) {
  const { items, load } = useWaiting(crewId_ => crewId_ === crewId, crewId);
  if (!items?.length) return null;
  return <div className="waiting" aria-label="Waiting for your OK">
    {items.map(item => <WaitingRow key={item.id} item={item} onDone={() => { load(); onAnswered?.(); }} />)}
  </div>;
}

/** On a desktop alert: the one change it is about. */
export function AlertChange({ actionId, onAnswered }: { actionId: string; onAnswered: () => void }) {
  const { items, load, failed } = useWaiting((_, id) => id === actionId, actionId);
  if (failed && items === null) return <p className="toast-note">Could not load it. <button type="button" className="toast-chip" onClick={load}>Try again</button></p>;
  if (items === null) return <p className="toast-note">Loading…</p>;
  if (!items.length) return <p className="toast-note">Already answered.</p>;
  return <WaitingRow item={items[0]} onDone={onAnswered} />;
}
