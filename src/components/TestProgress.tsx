import { Check, X } from "lucide-react";
import { useEffect, useState, type CSSProperties } from "react";
import type { FirstRunResult } from "../lib/firstRun";
import { parseTime } from "../lib/time";

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

/** A test as it runs: its steps with ticks, what it is doing now ("Reading 9 news feeds"),
 *  and how long it has taken, so the person can see it working and wait. */
export function TestProgress({ run }: { run: FirstRunResult }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);
  const started = run.started_at ? parseTime(run.started_at).getTime() : undefined;
  const elapsed = started ? Math.max(0, (now - started) / 1000) : 0;
  const live = run.live;
  const steps = live?.steps ?? [];
  return <div className="test-progress">
    {live?.second && <p className="tp-phase">Second run: checking it won't tell you the same thing twice</p>}
    {steps.length > 0 ? <ol className="tp-steps">
      {steps.map((step, i) => <li key={i} data-status={step.status}>
        <span className="tp-dot" aria-hidden="true">{step.status === "done" ? <Check size={11} strokeWidth={2.5} /> : step.status === "failed" ? <X size={11} /> : step.status === "running" ? <i className="tp-spin" /> : i + 1}</span>
        <span>{step.title}</span>
      </li>)}
    </ol> : <p className="tp-now"><i className="tp-spin" aria-hidden="true" />Getting ready</p>}
    {live?.now && <p className="tp-now"><i className="tp-spin" aria-hidden="true" />{live.now}</p>}
    {started && run.explore && run.limit_seconds ? <div className="tp-explore" role="timer" aria-label={`Exploring, ${clock(elapsed)} of ${clock(run.limit_seconds)}`}>
      <p><b>Exploring the site</b><span>{clock(Math.min(elapsed, run.limit_seconds))} of {clock(run.limit_seconds)}</span></p>
      <i style={{ ["--done" as string]: Math.min(1, elapsed / run.limit_seconds) } as CSSProperties} data-late={elapsed / run.limit_seconds > .75 || undefined} />
      <small>If it can't find its page by then, you can show it the way once.</small>
    </div> : started && <p className="tp-time">{clock(elapsed)} so far{run.limit_seconds ? ` · it stops by itself at ${clock(run.limit_seconds)}` : ""}</p>}
  </div>;
}

/** What a thorough test's second run showed, in a line. */
export function RepeatLine({ repeat }: { repeat: NonNullable<FirstRunResult["repeat"]> }) {
  if (repeat.quiet) return <p className="tp-repeat" data-tone="good"><Check size={13} aria-hidden="true" />Second run: it stayed quiet, as it should with nothing new.</p>;
  if (repeat.repeated) return <p className="tp-repeat" data-tone="warn">Second run: it would tell you the same thing again. Tell it in its room to skip what it already sent.</p>;
  return <p className="tp-repeat">Second run: it would send a different alert.</p>;
}
