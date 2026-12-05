import { plainError } from "../lib/shownText";
import { useEffect, useState } from "react";
import { Clock3 } from "lucide-react";
import { api } from "../lib/api";
import { parseTime } from "../lib/time";
import type { CrewInstance } from "../types";
import { pastRuns, whenWords, type PastRun } from "./RunHistory";
import { Report } from "./Report";

interface RoomReport extends PastRun { reminderStatus?: string }

export function useRoomUpdates(crew: CrewInstance, reload: number) {
  const [updates, setUpdates] = useState<RoomReport[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let sequence = 0;
    async function load() {
      const request = ++sequence;
      try {
        const retention = await api.chatRetention();
        let rows: RoomReport[];
        if (crew.trigger_type === "daily") {
          const reminders = await api.reminderHistory();
          rows = reminders.filter(r => r.crew_id === crew.id && !r.preview).map(r => ({
            id: r.id, at: r.scheduled_for, report: r.message, error: null, cards: [], calls: 0,
            state: "done" as const,
            reminderStatus: r.status || "recorded",
          }));
        } else {
          const [runs, tasks] = await Promise.all([api.crewRuns(crew.id), api.crewTasks(crew.id)]);
          rows = pastRuns(runs, tasks).filter(r => r.state !== "running");
        }
        const cutoff = Date.now() - 24 * 3600 * 1000;
        rows = rows.filter(r => !retention.hours || r.state === "needs" || parseTime(r.at).getTime() >= cutoff);
        if (active && request === sequence) { setUpdates(rows); setError(""); }
      } catch { if (active && request === sequence) setError("Updates could not load. Your work history is still available in Activity."); }
    }
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    window.addEventListener("mavo-chat-retention", load);
    return () => { active = false; window.clearInterval(timer); window.removeEventListener("mavo-chat-retention", load); };
  }, [crew.id, crew.last_run_at, crew.runtime_state, crew.trigger_type, reload]);
  return { updates, error };
}

/** Automatic results remain visibly different from answers to a direct question. */
export function RoomUpdate({ run }: { run: RoomReport }) {
  return <article className="room-update" data-state={run.state} aria-label="Agent update">
    <header><Clock3 size={13} aria-hidden="true" /><span>Agent update</span><time dateTime={run.at}>{whenWords(run.at)}</time></header>
    <Report compact text={run.report || (run.error ? plainError(run.error) : "") || (run.state === "stopped" ? "Stopped." : "No report was recorded.")} />
    {run.report && run.error && <p role="status">{plainError(run.error)}</p>}
    <details><summary>Work details</summary>
      {/* One row of soft pills: how it ended, then each step and how it went. */}
      <div className="work-chips">
        <span className="work-chip" data-status={run.state}>{run.reminderStatus ? `Reminder ${run.reminderStatus}` : run.state === "done" ? "Completed" : run.state === "needs" ? "Needs you" : run.state} · {run.calls} model {run.calls === 1 ? "call" : "calls"}</span>
        {run.steps?.map((step, n) => <span key={n} className="work-chip" data-status={step.status}>{step.title} · {step.status}</span>)}
      </div>
    </details>
  </article>;
}
