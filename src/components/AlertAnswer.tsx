import { ArrowUp } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import type { Reminder } from "../types";
import { AlertChange } from "./WaitingChanges";

/** The change an alert waits on ("action:<id>"), or null. */
export const actionOf = (reminder: Reminder) =>
  reminder.kind === "approval" && reminder.task_step_id?.startsWith("action:") ? reminder.task_step_id.slice(7) : null;

/** Whether this alert is a crew agent's question, answered here. */
export const isAgentQuestion = (reminder: Reminder) => reminder.kind === "question";

/** Whether an alert waits for the person's answer (it is never replaced while they read it). */
export const isAnswerable = (reminder: Pick<Reminder, "kind" | "task_step_id">) =>
  reminder.kind === "question" || (reminder.kind === "approval" && !!reminder.task_step_id?.startsWith("action:"));

/** Answering an alert on the desktop: Run, Approve or Deny a waiting change, or answer an agent's
 *  question with one of its choices or in the person's own words. Closing is never an answer. */
export function AlertAnswer({ reminder, onAnswered }: { reminder: Reminder; onAnswered: () => void }) {
  const action = actionOf(reminder);
  // A held command or script runs by its fingerprint, shown on the alert; another change is
  // approved as it is. Both answered here, never only "Open Actions".
  if (action) return <AlertChange actionId={action} onAnswered={onAnswered} />;
  if (!isAgentQuestion(reminder)) return null;
  return <QuestionAnswer id={reminder.id} choices={reminder.choices ?? []} compact onAnswered={onAnswered} />;
}

/** An agent's question answered: one of its choices, or the person's own words. The same on its
 *  desktop alert and in the agent's window; answered in one, it is done in the other. */
export function QuestionAnswer({ id, choices, compact = false, onAnswered }: { id: string; choices: string[]; compact?: boolean; onAnswered: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [closed, setClosed] = useState(false);
  const [sent, setSent] = useState(false);
  const current = useRef(id); current.current = id;
  const locked = useRef(false);
  useEffect(() => { setText(''); setBusy(false); setError(null); setClosed(false); setSent(false); locked.current = false; }, [id]);
  async function send(answer: string) {
    if (locked.current || busy || closed || sent || !answer.trim()) return;
    const target = id; locked.current = true;
    setBusy(true); setError(null);
    try { await api.answerReminder(target, answer.trim()); if (current.current === target) { setSent(true); onAnswered(); } }
    catch (e) {
      if (current.current !== target) return;
      // A stale question is not evidence that this reply was successfully applied.
      if (e instanceof ApiError && (e.status === 409 || e.status === 404)) { setClosed(true); return; }
      setError(e instanceof Error ? e.message : "Could not send your answer.");
    } finally {
      if (current.current === target) { locked.current = false; setBusy(false); }
    }
  }
  if (closed) return <div className="ask"><p role="status" className="toast-note">This question is no longer waiting for an answer.</p><button type="button" className="btn-quiet" onClick={onAnswered}>Refresh questions</button></div>;
  if (sent) return <p role="status" className="toast-note">Answer saved.</p>;
  // Its choices numbered, picked with a click or 1-6 on the keyboard; or the person's own words.
  const keys = (e: React.KeyboardEvent) => {
    if ((e.target as HTMLElement).tagName === "INPUT") return;
    const n = Number(e.key);
    if (n >= 1 && n <= choices.length) { e.preventDefault(); void send(choices[n - 1]); }
  };
  return <div className={"ask" + (compact ? " ask-compact" : "")} tabIndex={-1} onKeyDown={keys}>
    {error && <p role="alert" className="ask-error">{error}</p>}
    {choices.length > 0 && <ol className="decision-options" aria-label="Your call">{choices.map((choice, i) =>
      <li key={choice}><button type="button" disabled={busy} onClick={() => void send(choice)}><kbd>{i + 1}</kbd><span>{choice}</span></button></li>)}</ol>}
    <form className="ask-box" onSubmit={(e: FormEvent) => { e.preventDefault(); void send(text); }}>
      <input aria-label="Your answer" placeholder={choices.length ? "Or in your words…" : "Your answer"} value={text} maxLength={1000} disabled={busy} onChange={e => setText(e.target.value)} />
      <button type="submit" aria-label="Send" disabled={busy || !text.trim()}><ArrowUp size={15} /></button>
    </form>
  </div>;
}
