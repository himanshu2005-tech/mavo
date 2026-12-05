import { useEffect, useRef, useState } from "react";
import { BookOpenText, Check, LoaderCircle, X } from "lucide-react";
import { api } from "../lib/api";

export type Driving = { crew_id: string; name: string; page: { url: string; title: string } | null; recording?: boolean; steps?: number };

/** The site an agent's job names ("https://airouter.in", or a bare "airouter.in"), to start on. */
export function siteOf(text: string): string {
  const full = text.match(/https?:\/\/[^\s<>")]+/)?.[0].replace(/[.,;]+$/g, "");
  if (full) return full;
  const bare = text.match(/\b((?:[a-z0-9-]+\.)+[a-z]{2,})\b/i)?.[1];
  return bare ? "https://" + bare : "";
}

const host = (url: string) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } };

const NEED_NAMES: Record<string, string> = { "browser.click": "click", "browser.select": "choose from lists", "browser.fill": "type" };

/** What saving lets it do, in one line: "Saving lets it click and type on airouter.in." */
export function grantLine(needs: string[], url: string): string {
  const words = needs.map(n => NEED_NAMES[n]).filter(Boolean);
  if (!words.length) return "";
  const list = words.length === 1 ? words[0] : words.slice(0, -1).join(", ") + " and " + words[words.length - 1];
  return `Saving lets it ${list} on ${host(url)}, only where you did.`;
}

/** A small bot that floats on the screen while the person drives Mavo's browser: it watches the
 *  page they are on (its eyes follow) and reads exactly that page when they press Read. With
 *  Record on, the clicks that got them there are shown back after Read, to save as its steps
 *  (Let me do it first). */
export function DriveBot({ driving, onDone, onHold, onGrow, initial }: {
  driving: Driving; onDone: () => void;
  /** Read was pressed: keep showing me until I finish. */ onHold?: () => void;
  /** The steps list needs the larger window. */ onGrow?: (big: boolean) => void;
  /** For tests: start on the review of these steps. */ initial?: { steps: string[]; needs: string[] };
}) {
  const [phase, setPhase] = useState<"watch" | "reading" | "review" | "sent" | "error">(initial ? "review" : "watch");
  const [error, setError] = useState<string | null>(null);
  const [steps, setSteps] = useState<string[]>(initial?.steps ?? []);
  const [needs, setNeeds] = useState<string[]>(initial?.needs ?? []);
  const [shownAt, setShownAt] = useState<{ url: string; title: string } | null>(driving.page);
  const [recording, setRecording] = useState(!!driving.recording);
  const [busy, setBusy] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => { setRecording(!!driving.recording); }, [driving.recording]);
  useEffect(() => {
    if (phase !== "sent") return;
    const timer = window.setTimeout(() => done.current(), 2600);
    return () => window.clearTimeout(timer);
  }, [phase]);
  const page = driving.page;
  async function hand(shown: { url: string; title: string }) {
    await api.startCrew(driving.crew_id).catch(() => null); // opening the window paused it
    await api.readPage(driving.crew_id, shown.url, shown.title);
    setPhase("sent"); onGrow?.(false);
  }
  async function read() {
    if (!page) return;
    setPhase("reading"); setError(null); onHold?.();
    try {
      const result = await api.driveRead(driving.crew_id);
      setShownAt(result.page);
      if (result.steps?.length) { setSteps(result.steps); setNeeds(result.needs ?? []); setPhase("review"); onGrow?.(true); return; }
      await hand(result.page);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not read that page."); setPhase("error"); }
  }
  async function decide(save: boolean) {
    setBusy(true); setError(null);
    try {
      await api.driveSteps(driving.crew_id, save);
      if (shownAt) await hand(shownAt); else { setPhase("sent"); onGrow?.(false); }
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save the steps."); }
    finally { setBusy(false); }
  }
  async function record() {
    const next = !recording;
    setRecording(next); setError(null);
    try { await api.driveRecord(driving.crew_id, next); }
    catch (e) { setRecording(!next); setError(e instanceof Error ? e.message : "Could not record here."); }
  }
  async function cancel() {
    try { await api.driveCancel(driving.crew_id); await api.startCrew(driving.crew_id).catch(() => null); } finally { done.current(); }
  }
  if (phase === "review") {
    const grant = grantLine(needs, shownAt?.url ?? "");
    return <div className="drive-bot drive-review" data-phase="review" role="dialog" aria-label={`Save the steps for ${driving.name}`}>
      <header className="drive-head-row"><p className="drive-title">Check the steps. <b>{driving.name}</b> will repeat these steps on every run:</p></header>
      <ol className="drive-steps">{steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
      {grant && <p className="drive-grant">{grant}</p>}
      {error && <p className="drive-error" role="alert">{error}</p>}
      <div className="drive-review-actions">
        <button type="button" className="drive-read" disabled={busy} onClick={() => void decide(true)}>{busy ? <LoaderCircle size={14} className="animate-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />}Save steps</button>
        <button type="button" className="drive-skip" disabled={busy} onClick={() => void decide(false)}>Don’t save</button>
      </div>
    </div>;
  }
  const count = driving.steps ?? 0;
  const face = <span className="drive-face" aria-hidden="true" data-looking={!!page || undefined}>
    <svg viewBox="0 0 40 40"><rect className="drive-head" x="4" y="7" width="32" height="26" rx="9" /><g className="drive-eyes"><rect x="12" y="16" width="5" height="8" rx="2.5" /><rect x="23" y="16" width="5" height="8" rx="2.5" /></g><path className="drive-antenna" d="M20 7V3" /><circle className="drive-tip" cx="20" cy="3" r="2" /></svg>
  </span>;
  const close = <button type="button" className="drive-x" aria-label="Stop showing" title="Stop showing and give the browser back" disabled={phase === "reading"} onClick={() => void cancel()}><X size={14} /></button>;
  if (phase === "sent") return <div className="drive-bot drive-card" data-phase="sent" role="dialog" aria-label={`Show ${driving.name} a page`}>
    <header className="drive-head-row">{face}<p className="drive-title"><b>Got it.</b> {driving.name} is reading the page. Its result pops up here.</p></header>
  </div>;
  return <div className="drive-bot drive-card" data-phase={phase} role="dialog" aria-label={`Show ${driving.name} a page`}>
    <header className="drive-head-row">{face}<p className="drive-title">Show <b>{driving.name}</b> the page to read</p>{close}</header>
    <ol className="drive-guide">
      <li data-on={recording || undefined}>
        <i aria-hidden="true">1</i>
        <span className="drive-guide-text"><b>Record your clicks <em>(optional)</em></b>
          <small>{recording ? `Recording${count ? ` · ${count} step${count === 1 ? "" : "s"} so far` : ". Click through the site now"}` : "Turn on, then click through. Never passwords."}</small></span>
        <button type="button" role="switch" aria-checked={recording} aria-label="Record your clicks" className="drive-switch" disabled={phase === "reading"} onClick={() => void record()}><span /></button>
      </li>
      <li data-on={!!page || undefined}>
        <i aria-hidden="true">{page ? <Check size={11} strokeWidth={3} /> : 2}</i>
        <span className="drive-guide-text"><b>Go to the page in Mavo's browser</b>
          <small title={page?.url} className={phase === "error" ? "drive-error" : undefined} role={phase === "error" ? "alert" : undefined}>
            {phase === "error" ? error : page ? `You're on: ${page.title || host(page.url)}` : "Go to the page you want read"}</small></span>
      </li>
    </ol>
    <button type="button" className="drive-read" disabled={!page || phase === "reading"} onClick={() => void read()} title={page ? `Read ${host(page.url)}` : "Open a page first"}>
      {phase === "reading" ? <><LoaderCircle size={14} className="animate-spin" aria-hidden="true" />Reading this page…</> : <><BookOpenText size={14} aria-hidden="true" />Read this page</>}</button>
  </div>;
}
