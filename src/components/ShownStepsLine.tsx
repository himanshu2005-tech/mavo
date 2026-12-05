import { useEffect, useState } from "react";
import { api } from "../lib/api";

/** The steps the person showed an agent (Let me do it first), in one line, with Forget: what it
 *  repeats on every run before reading. Nothing when none were saved. */
export function ShownStepsLine({ crewId, reload = 0, initial }: { crewId: string; reload?: number; initial?: string[] }) {
  const [steps, setSteps] = useState<string[]>(initial ?? []);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (initial) return;
    let live = true;
    try { void api.shownSteps(crewId).then(r => { if (live) setSteps(r.steps); }).catch(() => undefined); } catch { /* not there */ }
    return () => { live = false; };
  }, [crewId, reload, initial]);
  if (!steps.length) return null;
  async function forget() {
    setBusy(true);
    try { await api.forgetSteps(crewId); setSteps([]); } finally { setBusy(false); }
  }
  return <p className="shown-steps" aria-label="The steps you showed it">
    <b>Your steps</b>
    <span title={steps.join(" → ")}>{steps.join(" → ")}</span>
    <button type="button" className="btn-quiet !px-1.5 !py-0.5" disabled={busy} onClick={() => void forget()} title="It finds its own way again; show it with Let me drive">Forget</button>
  </p>;
}
