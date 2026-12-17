import { Check, Clock3, Minus, X } from "lucide-react";
import { useState } from "react";
import type { Thought } from "../types";
import { appIcon, QUIET_ACTIONS } from "../lib/appIcon";

/** One thing the model did, as the person reads it: its own words, why (when it said), and how
 *  it ended. A thought ("think") is a row of its own, its reasoning under it. */
export interface TrailRow { key: string; text: string; state: "running" | "done" | "waiting" | "failed" | "declined"; why?: string; thought?: string; thinking: boolean;
  /** What it came back with, in a few words ("14 emails"); on a failure, why. */ result?: string;
  /** In a team: the teammate doing it. */ who?: string;
  /** The action, for its app's icon; never shown as text. */ op?: string }

const STATES = ["running", "done", "waiting", "failed", "declined"];

/** The run's actions in order, one row each (an action's later outcome updates its row). */
export function trailRows(thinking: Thought[] = [], finished = false): TrailRow[] {
  const rows: TrailRow[] = [];
  const seen = new Map<string, TrailRow>();
  for (const t of thinking) {
    if (t.tool !== "action" || !t.aid || QUIET_ACTIONS.has(t.op ?? "")) continue;
    const state = (STATES.includes(t.outcome ?? "") ? t.outcome : "done") as TrailRow["state"];
    const row = seen.get(t.aid);
    if (row) { row.state = state; row.text = t.text || row.text; row.why = t.why || row.why; row.result = t.result || row.result; row.who = t.who || row.who; continue; }
    const fresh: TrailRow = { key: t.aid, text: t.text, state, why: t.why, thought: t.thought, thinking: t.op === "think", result: t.result, who: t.who, op: t.op };
    seen.set(t.aid, fresh);
    rows.push(fresh);
  }
  // A run that ended has nothing still running: a line cut off by a stop shows as not done.
  if (finished) for (const row of rows) if (row.state === "running") row.state = "failed";
  return rows;
}

const SAID: Record<TrailRow["state"], string> = { running: "Working", done: "Done", waiting: "Waiting for your OK", failed: "Not done", declined: "Declined by you" };

/** The app it works in, as a small tile on the line; how it went is a small badge on its corner
 *  (a ring turns around it while it works). */
function Mark({ row }: { row: TrailRow }) {
  const Icon = appIcon(row.thinking ? "think" : row.op);
  const badge = row.state === "waiting" ? <Clock3 size={8} strokeWidth={3} /> : row.state === "failed" ? <X size={8} strokeWidth={3.5} />
    : row.state === "declined" ? <Minus size={8} strokeWidth={3.5} /> : row.state === "done" && !row.thinking ? <Check size={8} strokeWidth={3.5} /> : null;
  return <span className="at-tile" data-state={row.state} aria-label={row.thinking ? "Thinking" : SAID[row.state]}>
    <Icon size={12} strokeWidth={2} aria-hidden="true" />
    {badge && <i className="at-badge" aria-hidden="true">{badge}</i>}
  </span>;
}

const RECENT = 5; // while it works: the newest few, so the card stays short

/** A change waits for the person's OK right now. */
export function waitsForOk(thinking?: Thought[]): boolean {
  return trailRows(thinking).some(r => r.state === "waiting");
}

/** What the model is doing, action by action, live; once the task ends, folded into "How it was
 *  done". Nothing to click while it works but "Show all". */
export function ActionTrail({ thinking, running }: { thinking?: Thought[]; running: boolean }) {
  const [all, setAll] = useState(false);
  const rows = trailRows(thinking, !running);
  if (!rows.length) return null;
  // In a team, the teammate's name heads its run of lines, once each time the work passes on.
  const list = (shown: TrailRow[]) => <ol className="at-rows">
    {shown.flatMap((row, i) => [
      ...(row.who && row.who !== shown[i - 1]?.who ? [<li key={row.key + ":who"} className="at-who">{row.who}</li>] : []),
      <li key={row.key} data-state={row.state} data-thinking={row.thinking || undefined}>
        <Mark row={row} />
        <div className="at-body">
          <span className="at-line">
            <span className="at-text">{row.text}{row.state === "declined" && <span className="at-tag">Declined</span>}</span>
            {row.result && row.state !== "failed" && row.state !== "waiting" && <span className="at-result">{row.result}</span>}
          </span>
          {row.state === "failed" && row.result && <span className="at-why at-fail-why">{row.result}</span>}
          {row.thinking && row.thought ? <span className="at-thought">{row.thought}</span> : row.why ? <span className="at-why">{row.why}</span> : null}
        </div>
      </li>])}
  </ol>;
  if (!running) {
    const actions = rows.filter(r => !r.thinking).length;
    // The apps it worked in, as a row of small icons beside the count.
    const apps = [...new Map(rows.filter(r => !r.thinking).map(r => [appIcon(r.op), r])).keys()].slice(0, 5);
    return <details className="at-trail at-done">
      <summary><span className="at-apps" aria-hidden="true">{apps.map((Icon, i) => <i key={i}><Icon size={10} strokeWidth={2.2} /></i>)}</span>
        {actions} {actions === 1 ? "step" : "steps"}</summary>
      {list(rows)}
    </details>;
  }
  const hidden = all ? 0 : Math.max(0, rows.length - RECENT);
  return <div className="at-trail" aria-live="polite" aria-label="What it is doing">
    {hidden > 0 && <button type="button" className="at-more" onClick={() => setAll(true)}>Show {hidden} earlier</button>}
    {list(rows.slice(hidden))}
  </div>;
}
