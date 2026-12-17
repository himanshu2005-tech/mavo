import { ChevronRight, Clock3, Square, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { CrewCycle, Thought } from "../types";
import { ThoughtCard, isCard, toolTitle } from "./ThoughtCard";
import { ThinkingTalk } from "./ThinkingTalk";
import { ActionTrail, trailRows } from "./ActionTrail";

export interface LiveRow { key: string; text: string; state: "running" | "done" | "waiting" | "failed"; detail?: Thought }

/** What a run did and is doing, as rows the person reads: each action in its own words (its
 *  run_text), how it ended, and what it found (a page it read) to open. Lines a step says about
 *  itself ("Read 14 emails") are rows too; only the last can still be running. */
export function liveRows(thoughts: Thought[] = [], finished = false): LiveRow[] {
  const rows: LiveRow[] = [];
  const byAction = new Map<string, LiveRow>();
  for (const [n, t] of thoughts.entries()) {
    if (t.tool === "action" && t.aid) {
      const state = (["running", "done", "waiting", "failed"].includes(t.outcome ?? "") ? t.outcome : "done") as LiveRow["state"];
      const row = byAction.get(t.aid);
      if (row) { row.state = state; row.text = t.text || row.text; }
      else { const fresh = { key: t.aid, text: t.text, state }; byAction.set(t.aid, fresh); rows.push(fresh); }
    } else if (isCard(t)) {
      const owner = t.aid ? byAction.get(t.aid) : undefined;
      if (owner) {
        owner.detail = t;
        if (t.outcome === "refused" || t.outcome === "failed") owner.state = "failed";
      }
      else rows.push({ key: `c${n}`, text: toolTitle(t), state: t.outcome === "refused" || t.outcome === "failed" ? "failed" : t.outcome === "waiting" ? "waiting" : "done", detail: t });
    } else if (!t.label && t.text?.trim()) {
      if (rows.at(-1)?.text !== t.text) rows.push({ key: `l${n}`, text: t.text, state: "done" });
    }
  }
  // A plain line is done once anything comes after it; the last is happening now.
  const last = rows.at(-1);
  if (!finished && last && last.key.startsWith("l")) last.state = "running";
  return rows;
}

function Mark({ state }: { state: LiveRow["state"] }) {
  if (state === "running") return <span className="la-mark la-spin" aria-label="Working" />;
  if (state === "waiting") return <span className="la-mark la-wait" aria-label="Waiting for your OK"><Clock3 size={11} /></span>;
  if (state === "failed") return <span className="la-mark la-fail" aria-label="Not done"><X size={11} strokeWidth={3} /></span>;
  return <span className="la-mark la-done" aria-label="Done"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8.5l2.6 2.6L12 5.6" /></svg></span>;
}

/** The run's live mark: three bars rising and falling while it works, a tick when it is done,
 *  a soft dot while it waits for the person or after it stopped. */
function Pulse({ state }: { state: "running" | "waiting" | "done" | "stopped" }) {
  if (state === "done") return <span className="la-pulse" data-state="done" aria-label="Done"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8.5l2.6 2.6L12 5.6" /></svg></span>;
  if (state !== "running") return <span className="la-pulse" data-state={state} aria-label={state === "waiting" ? "Waiting for you" : "Stopped"}><i /></span>;
  return <span className="la-pulse" data-state="running" role="img" aria-label="Working"><i /><i /><i /></span>;
}

function seconds(from: string): number {
  const at = Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(from) ? from : from + "Z");
  return Math.max(0, Math.round((Date.now() - at) / 1000));
}

/** A run, live: its steps along the top with a progress bar and a clock, then each action as it
 *  happens, ticked off as it finishes. A row with something to show opens on a click. */
export function LiveActions({ cycle, onStop }: { cycle: CrewCycle; onStop?: () => Promise<void> }) {
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [now, setNow] = useState(() => seconds(cycle.started_at));
  useEffect(() => { if (cycle.status !== "running") return; const t = window.setInterval(() => setNow(seconds(cycle.started_at)), 1000); return () => window.clearInterval(t); }, [cycle.started_at, cycle.status]);
  const rows = liveRows(cycle.thoughts, cycle.status !== "running");
  const total = Math.max(1, cycle.total), done = cycle.done;
  const current = cycle.steps.find(s => s.status === "running" || s.status === "asking");
  const nowText = cycle.status === "needs_you" ? "Waiting for you" : current?.title === "Agent decides, through checked tools" ? "Working on your request" : current?.title ?? (cycle.status === "running" ? "Starting" : "Finished");
  return <div className="live-actions" aria-live="polite" data-status={cycle.status}>
    {/* What it is doing now: a live mark, the step in words (it rises in when the step
        changes), and plainly how far along it is. */}
    <div className="la-head">
      <Pulse state={cycle.status === "needs_you" ? "waiting" : cycle.status === "running" ? "running" : cycle.status === "done" ? "done" : "stopped"} />
      <div className="la-head-text">
        <span className="la-now" key={nowText}>{nowText}</span>
        <span className="la-sub">{cycle.status === "running" ? `Step ${Math.min(total, done + 1)} of ${total}` : `${done} of ${total} steps`} · <span className="la-clock">{now < 60 ? `${now}s` : `${Math.floor(now / 60)}m ${now % 60}s`}</span></span>
      </div>
      {onStop && <button type="button" className="btn-quiet" disabled={stopping} aria-label="Stop this run" onClick={async () => {
        setStopping(true); setError("");
        try { await onStop(); } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not stop this run."); }
        finally { setStopping(false); }
      }}><Square size={11} />{stopping ? "Stopping" : "Stop"}</button>}
    </div>
    {/* One segment per step: done ones filled, the current one breathing. Past 24 steps, one
        bar that fills instead. */}
    {total <= 24
      ? <div className="la-bar la-segments" aria-hidden="true">{Array.from({ length: total }, (_, i) =>
          <i key={i} data-state={i < done ? "done" : i === done && current ? "now" : "next"} />)}</div>
      : <div className="la-bar" aria-hidden="true"><i style={{ width: `${Math.round(((done + (current ? .5 : 0)) / total) * 100)}%` }} /></div>}
    <ThinkingTalk stages={cycle.stages} running={cycle.status === "running"} />
    {/* Each action as it happens, in its own words, with what it came back with: the same list
        a one-time task shows. Runs without actions keep their plain lines. Never folded away. */}
    {trailRows(cycle.thoughts).length > 0 ? <ActionTrail thinking={cycle.thoughts} running={cycle.status === "running" || cycle.status === "needs_you"} /> :
    <ol className="la-rows">
      {rows.map(row => <li key={row.key} data-state={row.state} data-open={open === row.key || undefined}>
        <button type="button" className="la-row" disabled={!row.detail} aria-expanded={row.detail ? open === row.key : undefined} onClick={() => setOpen(o => o === row.key ? null : row.key)}>
          <Mark state={row.state} /><span className="la-text">{row.text}</span>
          {row.detail && <ChevronRight size={13} className="la-more" aria-hidden="true" />}
        </button>
        {row.detail && open === row.key && <div className="la-detail"><ThoughtCard thought={row.detail} /></div>}
      </li>)}
      {!rows.length && <li data-state={cycle.status === "needs_you" ? "waiting" : "running"}><span className="la-row"><Mark state={cycle.status === "needs_you" ? "waiting" : "running"} /><span className="la-text">{cycle.status === "needs_you" ? "Waiting for your answer" : "Getting started"}</span></span></li>}
    </ol>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
