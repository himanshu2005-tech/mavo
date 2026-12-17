import { useEffect, useRef, useState } from "react";
import { BookOpenText, Check, Circle, LoaderCircle, Square, X } from "lucide-react";
import { api } from "../lib/api";

export type Driving = { crew_id: string; name: string; page: { url: string; title: string } | null; recording?: boolean; steps?: number;
  /** The last few clicks and pages to read, in plain words ("Click “Credits”"), newest last. */ recent?: string[];
  /** Pages marked to read so far (Read this page while recording). */ reads?: number };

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

/** A small card that floats on the screen while the person teaches an agent in Mavo's browser, on
 *  a track of three: Start recording, click through to the page (each click shows up as it is
 *  recorded), then Read this page, which shows the steps back to save. Saved, the agent repeats
 *  those clicks and reads that page on every run. "Just read it" reads the page without steps. */
export function DriveBot({ driving, onDone, onHold, initial }: {
  driving: Driving; onDone: () => void;
  /** Read was pressed: keep showing me until I finish. */ onHold?: () => void;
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
    setPhase("sent");
  }
  async function read() {
    if (!page) return;
    setPhase("reading"); setError(null); onHold?.();
    try {
      const result = await api.driveRead(driving.crew_id);
      setShownAt(result.page);
      if (result.steps?.length) { setSteps(result.steps); setNeeds(result.needs ?? []); setPhase("review"); return; }
      await hand(result.page);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not read that page."); setPhase("error"); }
  }
  async function decide(save: boolean) {
    setBusy(true); setError(null);
    try {
      await api.driveSteps(driving.crew_id, save);
      if (shownAt) await hand(shownAt); else { setPhase("sent"); }
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save the steps."); }
    finally { setBusy(false); }
  }
  async function record() {
    const next = !recording;
    setRecording(next); setError(null);
    try { await api.driveRecord(driving.crew_id, next); }
    catch (e) { setRecording(!next); setError(e instanceof Error ? e.message : "Could not record here."); }
  }
  // While recording, Read this page marks the page in front to read on the way, and recording
  // goes on (click, read, click, read); Finish ends it and shows the whole route to save.
  const [marked, setMarked] = useState<{ count: number; reads: number; recent: string[] } | null>(null);
  const [flash, setFlash] = useState(0);
  async function markPage() {
    setBusy(true); setError(null);
    try { const s = await api.driveMark(driving.crew_id); setMarked({ count: s.count, reads: s.reads, recent: s.recent }); setFlash(f => f + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not mark this page."); setPhase("error"); }
    finally { setBusy(false); }
  }
  async function cancel() {
    try { await api.driveCancel(driving.crew_id); await api.startCrew(driving.crew_id).catch(() => null); } finally { done.current(); }
  }
  // Where the person is, on a track of three: Record, Click to the page, Read & save.
  const stage = phase === "review" ? 3 : recording ? 2 : 1;
  const TRACK = ["Record", "Click & read", "Save"];
  const track = <ol className="drive-track" data-stage={stage} aria-label="How to teach it">
    {TRACK.map((label, i) =>
      <li key={label} data-state={i + 1 < stage ? "done" : i + 1 === stage ? "now" : undefined}>
        <i aria-hidden="true">{i + 1 < stage ? <Check size={10} strokeWidth={3.2} /> : i + 1}</i><span>{label}</span></li>)}
  </ol>;
  if (phase === "review") {
    const grant = grantLine(needs, shownAt?.url ?? "");
    return <div className="drive-bot drive-card drive-review" data-phase="review" role="dialog" aria-label={`Save the steps for ${driving.name}`}>
      {track}
      <p className="drive-title">Check the steps. <b>{driving.name}</b> will repeat these steps on every run:</p>
      <ol className="drive-steps">{steps.map((s, i) => <li key={i} style={{ animationDelay: `${i * 70}ms` }}>{s}</li>)}</ol>
      {grant && <p className="drive-grant">{grant}</p>}
      {error && <p className="drive-error" role="alert">{error}</p>}
      <div className="drive-review-actions">
        <button type="button" className="drive-read" disabled={busy} onClick={() => void decide(true)}>{busy ? <LoaderCircle size={14} className="animate-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />}Save steps</button>
        <button type="button" className="drive-skip" disabled={busy} onClick={() => void decide(false)}>Don’t save</button>
      </div>
    </div>;
  }
  // The poll and the last mark: whichever has seen more.
  const fresh = marked && (marked.reads > (driving.reads ?? 0) || marked.count > (driving.steps ?? 0));
  const count = fresh ? marked.count : driving.steps ?? 0;
  const reads = fresh ? marked.reads : driving.reads ?? 0;
  const recent = fresh ? marked.recent : driving.recent ?? [];
  const face = <span className="drive-face" aria-hidden="true" data-looking={!!page || undefined}>
    <svg viewBox="0 0 40 40"><rect className="drive-head" x="4" y="7" width="32" height="26" rx="9" /><g className="drive-eyes"><rect x="12" y="16" width="5" height="8" rx="2.5" /><rect x="23" y="16" width="5" height="8" rx="2.5" /></g><path className="drive-antenna" d="M20 7V3" /><circle className="drive-tip" cx="20" cy="3" r="2" /></svg>
  </span>;
  const close = <button type="button" className="drive-x" aria-label="Stop showing" title="Stop showing and give the browser back" disabled={phase === "reading"} onClick={() => void cancel()}><X size={14} /></button>;
  if (phase === "sent") return <div className="drive-bot drive-card" data-phase="sent" role="dialog" aria-label={`Show ${driving.name} a page`}>
    <div className="drive-sent">{face}<p className="drive-title"><b>Got it.</b> {driving.name} is reading the page. Its result pops up here.</p></div>
  </div>;
  const where = page ? `You're on: ${page.title || host(page.url)}` : "Open the page in Mavo's browser";
  const said = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  return <div className="drive-bot drive-card" data-phase={phase} data-recording={recording || undefined} role="dialog" aria-label={`Show ${driving.name} a page`}>
    <header className="drive-head-row">{face}<p className="drive-title">Teach <b>{driving.name}</b> the way to its pages</p>{close}</header>
    {track}
    {recording
      ? <div className="drive-feed" aria-live="polite">
          <p className="drive-feed-head"><span className="drive-rec-dot" aria-hidden="true" />Recording<em>{count || reads ? `${said(count, "click")} · ${said(reads, "page")} to read` : "click through the site"}</em></p>
          <ol>{recent.length
            ? recent.map((s, i) => <li key={`${count + reads - recent.length + i}:${s}`} data-read={s.startsWith("Read this page") || undefined}>{s.startsWith("Read this page") && <BookOpenText size={12} aria-hidden="true" />}{s}</li>)
            : <li className="drive-feed-empty">Click to a page, press Read this page, and go on: click, read, click, read. Never passwords.</li>}</ol>
        </div>
      : <p className="drive-hint">Press <b>Start recording</b> and click through the site. On each page it should read, press <b>Read this page</b>, then go on. Each run, it walks the same way and reads every one.</p>}
    <p className={phase === "error" ? "drive-where drive-error" : "drive-where"} title={page?.url} role={phase === "error" ? "alert" : undefined}>
      {phase === "error" ? error : where}</p>
    <div className="drive-actions">
      {recording
        ? <><button key={flash} type="button" className="drive-read" data-flash={flash || undefined} disabled={!page || busy || phase === "reading"} onClick={() => void markPage()} title={page ? `Read ${host(page.url)} on the way, then keep going` : "Open a page first"}>
              {busy ? <LoaderCircle size={14} className="animate-spin" aria-hidden="true" /> : <BookOpenText size={14} aria-hidden="true" />}Read this page</button>
            <button type="button" className="drive-skip drive-finish" disabled={!page || phase === "reading" || busy} onClick={() => void read()} title="Finish and check the steps">
              {phase === "reading" ? <LoaderCircle size={13} className="animate-spin" aria-hidden="true" /> : <Square size={11} aria-hidden="true" />}Finish</button></>
        : <><button type="button" className="drive-read drive-start" disabled={phase === "reading"} onClick={() => void record()}><Circle size={11} fill="currentColor" aria-hidden="true" />Start recording</button>
            <button type="button" className="drive-skip" disabled={!page || phase === "reading"} onClick={() => void read()} title={page ? `Read ${host(page.url)} without recording` : "Open a page first"}>Just read it</button></>}
    </div>
  </div>;
}
