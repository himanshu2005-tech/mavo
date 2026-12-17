import { useEffect, useRef, useState } from "react";
import { BookOpenText, Check, Compass, LoaderCircle, MousePointerClick, Play } from "lucide-react";
import { api } from "../lib/api";
import { siteOf } from "./DriveBot";

const STEPS = [
  { icon: MousePointerClick, text: "Mavo's browser opens. Press Start recording and click your way through the site." },
  { icon: BookOpenText, text: "On every page it should read, press Read this page, then keep going." },
  { icon: Check, text: "Press Finish, save the steps, and test it again. It walks your way on every run." },
];

/** When a browsing agent's test could not find its way on the site within its 3 minutes: offer to
 *  show it once (Let me drive), follow along while the person does, then test it again with the
 *  route they showed. */
export function TeachIt({ crewId, job, message, busy, onTestAgain }: {
  crewId: string; job: string; message?: string; busy?: boolean; onTestAgain: () => void;
}) {
  const [phase, setPhase] = useState<"offer" | "teaching" | "taught">("offer");
  const [steps, setSteps] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const seen = useRef(false);

  // While teaching: the card at the corner of the screen does the work; this follows until it
  // closes, then shows what was saved.
  useEffect(() => {
    if (phase !== "teaching") return;
    let live = true;
    const look = () => void api.driving().then(async d => {
      if (!live) return;
      if (d.driving?.crew_id === crewId) { seen.current = true; return; }
      if (!seen.current) return;
      const saved = await api.shownSteps(crewId).catch(() => ({ steps: [] as string[] }));
      if (!live) return;
      setSteps(saved.steps); setPhase(saved.steps.length ? "taught" : "offer");
      if (!saved.steps.length) setError("No steps were saved. Teach it again, and press Save steps at the end.");
    }).catch(() => undefined);
    const timer = window.setInterval(look, 1500);
    look();
    return () => { live = false; window.clearInterval(timer); };
  }, [phase, crewId]);

  async function teach() {
    setError(null); seen.current = false;
    try { await api.driveStart(crewId, siteOf(job) || "https://www.google.com"); setPhase("teaching"); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not open Mavo's browser."); }
  }

  return <section className="teach" data-phase={phase} aria-label="Teach it the way">
    <header className="teach-head">
      <span className="teach-mark" aria-hidden="true">{phase === "taught" ? <Check size={17} /> : <Compass size={17} />}</span>
      <div className="min-w-0">
        <h4>{phase === "taught" ? "It knows the way now" : phase === "teaching" ? "Show it the way" : "It couldn't find its way"}</h4>
        <p>{phase === "taught" ? `${steps.length} steps saved. Test it again to see it walk them.`
          : phase === "teaching" ? "Use the card at the bottom right of your screen. This updates when you finish."
          : message || "It explored the site for 3 minutes without finding its page."}</p>
      </div>
    </header>
    {phase === "taught"
      ? <ol className="teach-route">{steps.map((s, i) => <li key={i} style={{ animationDelay: `${i * 80}ms` }} data-read={s.startsWith("Read this page") || undefined}>{s}</li>)}</ol>
      : <ol className="teach-steps">{STEPS.map(({ icon: Icon, text }, i) =>
          <li key={i} style={{ animationDelay: `${120 + i * 110}ms` }}><span aria-hidden="true"><Icon size={14} /></span>{text}</li>)}</ol>}
    {error && <p className="teach-error" role="alert">{error}</p>}
    <div className="teach-actions">
      {phase === "offer" && <button type="button" className="btn-primary" onClick={() => void teach()}><MousePointerClick size={14} />Teach it the way</button>}
      {phase === "teaching" && <span className="teach-live" role="status"><LoaderCircle size={14} className="animate-spin" aria-hidden="true" />Waiting for you to finish in Mavo's browser…</span>}
      {phase === "taught" && <button type="button" className="btn-primary" disabled={busy} onClick={onTestAgain}><Play size={13} />Test it again</button>}
      {phase === "offer" && <button type="button" className="btn-quiet" disabled={busy} onClick={onTestAgain}>Just test again</button>}
    </div>
  </section>;
}
