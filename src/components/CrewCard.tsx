import { LoaderCircle, Play, Plus, Square } from "lucide-react";
import { workerLabel } from "../lib/crewStatus";
import { clockTime } from "../lib/time";
import type { CrewInstance } from "../types";
import { CrewArt, artStyle } from "./CrewArt";
import { identityColor, identityStyle } from "../lib/identityColors";

const clock = (value: string) => { const [h, m] = value.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h >= 12 ? "pm" : "am"}`; };
import { every } from "../lib/library";

/** One line that says when a Crew acts. */
/** When the job ends, if it does: "until a guest is booked, or 30 Nov"; "Done" once it has. */
export function endLine(plan?: { run_until?: string | null; goal?: string | null; finished?: unknown; draft?: { run_until?: string | null; goal?: string | null } } | null): string {
  if (!plan) return "";
  if (plan.finished) return "Done";
  const until = plan.run_until ?? plan.draft?.run_until;
  const goal = plan.goal ?? plan.draft?.goal;
  const day = until ? new Date(until + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
  if (goal && day) return `until ${goal}, or ${day}`;
  if (goal) return `until ${goal}`;
  return day ? `until ${day}` : "";
}

const DAY_NAMES = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"];
/** The days an agent works, as a person says them: "Weekdays", "Fridays", "Mondays and Thursdays". */
export function dayWords(days: number[]): string {
  const set = [...new Set(days)].sort();
  if (set.join() === "0,1,2,3,4") return "Weekdays";
  if (set.join() === "5,6") return "Weekends";
  const names = set.map(d => DAY_NAMES[d]);
  return names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names[0];
}

export function triggerLine(crew: CrewInstance): string {
  switch (crew.trigger_type) {
    case "daily": {
      const on = crew.daily_triggers?.filter(t => t.enabled) ?? [];
      const times = on.length ? on.map(t => t.time) : crew.schedule_time ? [crew.schedule_time] : [];
      // A one-day reminder says its date, and a reminder on some days says which: "Daily at 6 PM"
      // for one that only goes off on Sundays (or once, on 20 December) was wrong.
      const dates = [...new Set(on.map(t => t.on_date).filter(Boolean))] as string[];
      if (on.length && dates.length && on.every(t => t.on_date))
        return "On " + dates.map(d => new Date(d + "T00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" })).join(", ") + " at " + [...new Set(times)].map(clock).join(", ");
      const days = on[0]?.weekdays;
      if (days && days.length < 7 && on.every(t => !t.on_date && t.weekdays.join() === days.join()))
        return dayWords(days) + " at " + [...new Set(times)].map(clock).join(", ");
      return times.length ? "Daily at " + times.map(clock).join(", ") : "Daily";
    }
    case "interval": {
      if (!crew.schedule_time) return every(crew.review_interval_minutes);
      const days = crew.daily_triggers?.[0]?.weekdays;
      if (days && days.length < 7) return dayWords(days) + " at " + clock(crew.schedule_time);
      const span = Math.round((crew.review_interval_minutes ?? 1440) / 1440);
      return (span === 7 ? "Every week at " : span > 1 ? `Every ${span} days at ` : "Every day at ") + clock(crew.schedule_time);
    }
    case "gmail_message": return "When mail arrives";
    case "calendar_changed": return "When your calendar changes";
    case "tasks_changed": return "When your tasks change";
    case "whatsapp_message": return "When a WhatsApp message arrives";
    default: return "When you ask";
  }
}

/** A message on an agent that is retrying by itself, or resting until tomorrow, is not a call
 *  for the person: only an agent that stopped or asks for something is. */
export function needsPerson(crew: Pick<CrewInstance, "last_runtime_error" | "runtime_state">): boolean {
  return !!crew.last_runtime_error && !["waiting", "working", "budget_paused"].includes(crew.runtime_state ?? "");
}

function tone(crew: CrewInstance): "run" | "work" | "warn" | "off" {
  if (crew.status === "draft") return "off";
  if (needsPerson(crew) || crew.runtime_state === "error" || crew.runtime_state === "needs_input" || crew.configuration_plan?.phase === "needs_access") return "warn";
  if (!crew.is_running) return "off";
  return crew.runtime_state === "working" ? "work" : "run";
}

export function CrewCard({ crew, busy, onOpen, onToggle }: { crew: CrewInstance; busy: boolean; onOpen: () => void; onToggle: () => void }) {
  const state = tone(crew);
  return <article className="crew-card" style={{...artStyle(crew.template_id),...identityStyle(identityColor(`crew:${crew.id}`))}} data-running={crew.is_running} data-tone={state}>
    <button className="crew-card-hit" aria-label={`Open ${crew.name}`} onClick={onOpen} />
    <div className="crew-art">
      <CrewArt template={crew.template_id} />
      <span className="crew-chip"><i />{workerLabel(crew)}</span>
    </div>
    <div className="crew-body">
      <h3>{crew.name}</h3>
      <p>{[triggerLine(crew), endLine(crew.configuration_plan)].filter(Boolean).join(" · ")}</p>
      <div className="crew-foot">
        <span>{crew.is_running && crew.next_run_at && crew.trigger_type !== "daily" ? "Next " + clockTime(crew.next_run_at) : needsPerson(crew) ? "Needs attention" : " "}</span>
        <button className="crew-toggle" data-on={crew.is_running} aria-label={`${crew.is_running ? "Stop" : "Run"} ${crew.name}`} disabled={busy} onClick={onToggle}>
          {busy ? <LoaderCircle size={13} className="animate-spin" /> : crew.is_running ? <Square size={11} fill="currentColor" /> : <Play size={11} fill="currentColor" />}
          {crew.is_running ? "Stop" : "Run"}
        </button>
      </div>
    </div>
  </article>;
}

export function DraftCard({ crew, onContinue, onDiscard }: { crew: CrewInstance; onContinue: () => void; onDiscard?: () => void }) {
  return <article className="crew-card is-draft" style={{...artStyle(crew.template_id),...identityStyle(identityColor(`crew:${crew.id}`))}} data-running="false" data-tone="off">
    <button className="crew-card-hit" aria-label={`Continue ${crew.name}`} onClick={onContinue} />
    <div className="crew-art"><CrewArt template={crew.template_id} /><span className="crew-chip"><i />Not added yet</span></div>
    <div className="crew-body"><h3>{crew.name}</h3><p>Finish setup in chat</p>
      <div className="crew-foot">{onDiscard ? <button type="button" className="crew-discard" onClick={onDiscard}>Discard</button> : <span>&nbsp;</span>}<span className="crew-toggle" data-on="false">Continue</span></div></div>
  </article>;
}

export function NewCrewCard({ onClick }: { onClick: () => void }) {
  return <button className="crew-card crew-new" onClick={onClick}><span className="new-orb"><Plus size={26} strokeWidth={1.6} /></span><span className="new-title">New Crew</span><span className="new-note">Tell Mavo what you need</span></button>;
}
