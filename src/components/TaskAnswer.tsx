import { ArrowUp } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import type { TaskStepView } from "../types";

export const taskQuestionOpen = (status: string, step: Pick<TaskStepView, 'ask'> | null) =>
  ['running', 'needs_you'].includes(status) && !!step?.ask;

/** Load and answer the exact durable task/step. An offline API is not an answered question. */
export function TaskAnswer({ runId, stepId, onAnswered }: { runId: string; stepId: string; onAnswered: () => void }) {
  const [step, setStep] = useState<TaskStepView | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  const [sent, setSent] = useState(false);
  const key = `${runId}:${stepId}`;
  const current = useRef(key); current.current = key;
  const locked = useRef(false);
  useEffect(() => { setText(''); setBusy(false); setSent(false); locked.current = false; }, [runId, stepId]);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(null); setGone(false); setStep(null);
    api.task(runId).then(run => {
      if (!active) return;
      const found = run.steps.find(s => s.id === stepId) ?? null;
      setStep(found);
      setGone(!taskQuestionOpen(run.status, found));
    }).catch(reason => {
      if (!active) return;
      if (reason instanceof ApiError && reason.status === 404) setGone(true);
      else setError(reason instanceof Error ? reason.message : 'Could not load this question.');
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [runId, stepId, reload]);

  async function send(answer: string) {
    if (!answer.trim() || busy || locked.current || gone || sent || !step) return;
    const target = key; locked.current = true;
    setBusy(true); setError(null);
    try { await api.answerTask(runId, answer.trim(), stepId); if (current.current === target) { setSent(true); onAnswered(); } }
    catch (reason) {
      if (current.current !== target) return;
      if (reason instanceof ApiError && [404,409].includes(reason.status)) setGone(true);
      else setError(reason instanceof Error ? reason.message : "Could not send your answer.");
    } finally { if (current.current === target) { locked.current = false; setBusy(false); } }
  }

  if (loading) return <p className="toast-note" role="status">Loading question…</p>;
  if (sent) return <p className="toast-note" role="status">Answer saved.</p>;
  if (gone) return <p className="toast-note" role="status">This question is no longer waiting for an answer.</p>;
  if (!step) return <div><p role="alert" className="ask-error">{error || 'Could not load this question.'}</p><button type="button" className="btn-quiet" onClick={() => setReload(n => n+1)}>Retry loading question</button></div>;
  return <div className="ask ask-compact">
    {error && <p role="alert" className="ask-error">{error}</p>}
    {step.choices?.length ? <div className="toast-choices" role="group" aria-label="Your call">{step.choices.map((choice, i) =>
      <button key={choice} type="button" className={i === 0 ? "toast-done" : "toast-chip"} disabled={busy} onClick={() => void send(choice)}>{choice}</button>)}</div> : null}
    {/* Always a box too: "yes continue", or "fix only the timer bug". */}
    <form className="ask-box" aria-label={`Answer ${step.title || stepId}`} onSubmit={(e: FormEvent) => { e.preventDefault(); void send(text); }}>
      <input aria-label="Your answer" placeholder={step.choices?.length ? "Or in your words…" : "Your answer"} value={text} maxLength={2000} disabled={busy} onChange={e => setText(e.target.value)} />
      <button type="submit" aria-label="Send" disabled={busy || !text.trim()}><ArrowUp size={15} /></button>
    </form>
  </div>;
}
