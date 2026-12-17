import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { cursorPosition, getCurrentWindow } from "@tauri-apps/api/window";
import { ArrowUpRight, BellDot, BellOff, Bot, ChevronLeft, ChevronRight, CircleAlert, Plus, Power } from "lucide-react";
import { QuickCreate } from "../components/QuickCreate";
import { CrewQuickList } from "../components/CrewQuickList";
import { OPEN_ASK, OPEN_CREW, OPEN_PAGE } from "../lib/openCrew";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { MUTE_CHOICES, countdown, useMute } from "../lib/mute";
import { ReminderWatcher } from "../components/ReminderWatcher";
import { DesktopUpdateCard, ago, isGlance, needsYou } from "../components/DesktopUpdateCard";
import { DriveBot, type Driving } from "../components/DriveBot";
import { CrownAlert } from "../components/CrownAlert";
import type { Reminder } from "../types";
import { isActionLog } from "../components/ActionLog";
import { latexWords, markWords, oneLine } from "../lib/oneLine";
import { speakText, stopSpeaking } from "../lib/voice";
/** The desktop icon's mark: always this thin "M" on its dark tile. The person asked for it to
 *  stay this way; the brand logo elsewhere does not replace it. */
function MavoMark() {
  return <svg className="orb-mark" data-desktop-mark="thin-m" width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4.5 19V6.2c0-.5.6-.7.9-.3L12 14.4l6.6-8.5c.3-.4.9-.2.9.3V19" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/></svg>;
}

type Status = { paused: boolean; running: number; pending: number; needs?: { id: string; name: string; reason: string }[]; working?: string[] };


/** The first thing an update says, as one plain line. */
export function firstLine(message: string): string {
  // An agent's step log reads as its first step and what came back, never its raw tags
  // ("windows.clean_temp {…}" showed in the strip until the card was opened).
  if (isActionLog(message)) return oneLine(message).slice(0, 160);
  const line = message.split(/\r?\n/).map(l => l.trim()).find(l => l && !/^(note:|picture: )/i.test(l)) ?? "";
  return markWords(latexWords(line)).replace(/`/g, "").trim().slice(0, 160);
}

/** The updates that came while the laptop was closed (or Mavo was muted): newest first, each one
 *  opens as its card, and Clear all puts them away. */
export function MissedList({ items, busy, error, onBack, onClear, onOpen }: {
  items: Reminder[]; busy: boolean; error: string | null; onBack: () => void; onClear: () => void; onOpen: (item: Reminder) => void;
}) {
  return <section className="surface orb-menu dmenu dlist missed" aria-label="Missed updates">
    <header className="dmenu-head">
      <button className="dmenu-back" aria-label="Back" onClick={onBack}><ChevronLeft size={15} /></button>
      <span className="dmenu-title">Missed</span>
      {items.length > 0 && <button className="dmenu-pill" disabled={busy} onClick={onClear}>Clear all</button>}
    </header>
    {items.length === 0
      ? <p className="missed-empty">Nothing missed.</p>
      : <ul className="missed-list">{[...items].reverse().map(item => <li key={item.id}>
          <button onClick={() => onOpen(item)}>
            <span className="missed-row"><b>{item.crew_name}</b><time dateTime={item.scheduled_for}>{ago(item.scheduled_for)}</time></span>
            <span className="missed-text">{firstLine(item.message)}</span>
          </button>
        </li>)}</ul>}
    {error && <p role="alert" className="toast-error">{error}</p>}
  </section>;
}

/** The desktop icon. Rest the pointer on it and a small menu opens: Open Mavo, Mute for a while,
 * or Quit (which stops everything). Click it to keep the menu open; drag it to move it. */
export function StatusOverlay() {
  const [missed, setMissed] = useState<Reminder[]>([]);
  const [deliveryError, setDeliveryError] = useState<string | null>(null);
  // Keep one watcher mounted across pill/card/menu transitions. Remounting reset
  // delivery IDs and could replay unread popups or starve later ones.
  return <><ReminderWatcher onMissed={setMissed} onError={setDeliveryError} /><StatusOverlayContent missed={missed} setMissed={setMissed} deliveryError={deliveryError} /></>;
}

const MORPH_OUT_MS = 110;
const reducedMotion = () => typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
/** Which corner of the screen the icon is in ("bottom-right"…): the card grows out of it. */
function corner(): string {
  if (typeof window === "undefined" || !window.screen) return "bottom-right";
  const x = window.screenX + window.outerWidth / 2, y = window.screenY + window.outerHeight / 2;
  const s = window.screen as Screen & { availLeft?: number; availTop?: number };
  const middle = (s.availLeft ?? 0) + s.availWidth / 2;
  const right = x >= middle, bottom = y >= (s.availTop ?? 0) + s.availHeight / 2;
  // At the top middle (where the icon starts) a card drops straight down from it.
  if (!bottom && Math.abs(x - middle) <= window.outerWidth / 2 + 60) return "top-center";
  return `${bottom ? "bottom" : "top"}-${right ? "right" : "left"}`;
}

/** How long a routine update stays out, and again after the pointer leaves it. */
export const FOLD_MS = 8000;
const FOLD_AGAIN_MS = 4000;

/** The pointer is on something to read: the window takes focus, or Windows gives it no mouse
 *  wheel and a long notification stays where it is. Arriving alerts still never take it. */
function readHere() {
  void invoke("focus_status").catch(() => undefined);
}

function StatusOverlayContent({ missed, setMissed, deliveryError }: {
  missed: Reminder[]; setMissed: React.Dispatch<React.SetStateAction<Reminder[]>>; deliveryError: string | null;
}) {
  const [expanded, setExpanded] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [localError, setError] = useState<string | null>(null);
  const error = deliveryError ?? localError;
  const [busy, setBusy] = useState(false);
  const [confirmQuit, setConfirmQuit] = useState(false);
  const [reminder, setReminder] = useState<Reminder | null>(null);
  const [voice, setVoice] = useState<"ready" | "speaking" | "unavailable">("ready");
  const [peek, setPeek] = useState(false);
  // An arriving alert: the crown at the top middle of the screen, until it is opened or folds.
  const [crown, setCrown] = useState(false);
  const [fromCrown, setFromCrown] = useState(false);
  const [foldKey, setFoldKey] = useState(0);
  const [foldFor, setFoldFor] = useState(FOLD_MS);
  const [reader, setReader] = useState(false);
  const [resizing, setResizing] = useState(false);
  const [morph, setMorph] = useState<"out" | "grow" | "shrink" | null>(null);
  const morphTimer = useRef<number | undefined>(undefined);
  // Updates that came while the laptop was closed: kept here, not popped up one after another.
  const [showMissed, setShowMissed] = useState(false);
  const [showCrew, setShowCrew] = useState(false); // the agents, as a list in the menu
  const [showCreate, setShowCreate] = useState(false); // New agent: a short chat, then its setup
  const opening = useRef(false); // a missed update opened from the list: straight to the card
  const peekTimer = useRef<number | undefined>(undefined);
  const overPill = useRef(false);
  const { seconds, muted, mute, unmute } = useMute();
  const pointer = useRef<{ x: number; y: number; dragged: boolean } | null>(null);
  const hoverTimer = useRef<number | undefined>(undefined);
  const leaveTimer = useRef<number | undefined>(undefined);
  // A routine update folds back into the icon after a while (still unread there, one click
  // away); one that needs the person stays until they act. The pointer on it holds it open.
  const foldTimer = useRef<number | undefined>(undefined);
  const overToast = useRef(false);
  const fading = useRef(false);
  const current = useRef<Reminder | null>(null);
  current.current = reminder;
  const fold = useRef(() => {});
  fold.current = () => {
    const holding = overToast.current || reader || !!document.activeElement?.closest?.(".toast-stage");
    if (!fading.current || !current.current) return;
    if (holding) { foldTimer.current = window.setTimeout(() => fold.current(), FOLD_AGAIN_MS); return; }
    fading.current = false;
    void expand(false);
  };
  function armFold(ms: number) {
    window.clearTimeout(foldTimer.current);
    if (fading.current) foldTimer.current = window.setTimeout(() => fold.current(), ms);
  }
  useEffect(() => () => window.clearTimeout(foldTimer.current), []);
  // Where the icon sits decides how what opens from it is laid out: at the top middle (where it
  // starts) the icon stays on top and the menu drops down from it. Checked after every change,
  // as the window has moved by then.
  useEffect(() => { document.documentElement.dataset.dock = corner(); });

  async function refresh() {
    try {
      setStatus(await api.desktopStatus());
      setError(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Mavo is reconnecting."); }
  }
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(timer); }, []);
  // Let me drive: while the person is showing an agent a page, the bot floats here with Read.
  // Once they press Read it stays (reading, then "got it") until it finishes on its own.
  const [driving, setDriving] = useState<Driving | null>(null);
  const holding = useRef(false);
  const shown = useRef<string | null>(null);
  useEffect(() => {
    let live = true;
    const look = () => void api.driving().then(d => {
      if (!live || holding.current) return;
      const next = d.driving;
      // The bot is a card of one size; anything else resizing the window (the menu, an update)
      // left it squeezed into the wrong shape, so its size is checked on every look.
      const wrong = Math.abs(window.innerWidth - 380) > 12 || Math.abs(window.innerHeight - 320) > 12;
      if (next && (shown.current !== next.crew_id || wrong)) {
        shown.current = next.crew_id;
        void invoke("status_expanded", { expanded: true, peek: false, glance: true, drive: true }).catch(() => undefined);
      }
      if (!next && shown.current) { shown.current = null; void expand(false); }
      setDriving(next);
    }).catch(() => undefined);
    look();
    const timer = window.setInterval(look, 1500);
    return () => { live = false; window.clearInterval(timer); };
  }, []);
  function stopDriving() { holding.current = false; shown.current = null; setDriving(null); void expand(false); }

  useEffect(() => {
    let active = true;
    function show(value: Reminder | null) {
      if (!active) return;
      setReminder(value);
      setReader(false);
      if (value && opening.current) {
        opening.current = false;
        setCrown(false); setFromCrown(false);
        setExpanded(true); setPeek(false); setShowMissed(false); setError(null);
        void invoke("status_expanded", { expanded: true, peek: false }).catch(e => setError(String(e)));
        return;
      }
      window.clearTimeout(foldTimer.current);
      fading.current = !!value && !value.preview && !needsYou(value);
      if (value) {
        // New work is readable immediately, including while the main app is open. A routine
        // one folds back into the icon after FOLD_MS, still unread there; never one that needs
        // the person.
        setExpanded(true); setPeek(false); setError(null); setCrown(true); setFromCrown(false);
        setFoldFor(FOLD_MS); setFoldKey(k => k + 1);
        void invoke("status_expanded", { expanded: true, peek: false, crown: true }).catch(e => setError(String(e)));
        armFold(FOLD_MS);
        window.clearTimeout(peekTimer.current);
        // A reminder is read aloud as before; any other alert when the person chose "Read new
        // alerts aloud". In their chosen voice.
        void api.voice().catch(() => null).then(v => {
          if (active && (value.kind !== "crew_update" || v?.auto)) void speakText(value.message, s => setVoice(s === "unavailable" ? "unavailable" : s === "speaking" ? "speaking" : "ready"), v ?? undefined);
        });
      }
    }
    const registered = listen<Reminder>("reminder-updated", e => show(e.payload));
    const cleared = listen("reminder-cleared", () => { if (active) { setReminder(null); stopSpeaking(); void expand(false); } });
    void registered.then(() => invoke<Reminder | null>("pending_reminder")).then(show).catch(e => { if (active) setError(String(e)); });
    return () => { active = false; void registered.then(f => f()); void cleared.then(f => f()); stopSpeaking(); };
  }, []);

  /** Opens the menu (or, with `list`, the Missed list or the agents) or folds it into the icon.
   *  The lists take a taller window; nothing ever covers the screen. */
  async function expand(value: boolean, list: boolean | "list" | "create" = false) {
    window.clearTimeout(peekTimer.current);
    try {
      const compose = value && list === "create";
      const glance = value && !list && !!current.current && isGlance(current.current);
      await invoke("status_expanded", { expanded: value, peek: false, missed: value && !!list && !compose, fan: false, glance, compose });
      setReader(false);
      setCrown(false); if (!value) setFromCrown(false);
      setPeek(false); setExpanded(value); setShowMissed(value && list === true); setShowCrew(value && list === "list"); setShowCreate(compose);
      // Typing an agent's job holds the panel open: moving the pointer away must not fold it.
      if (compose) setPinned(true);
      if (!value) { setPinned(false); setConfirmQuit(false); }
    }
    catch (e) { setError(String(e)); }
  }
  /** The crown opened: the full card drops down from it and stays until the person is done. */
  async function openFromCrown() {
    const value = current.current;
    if (!value) return;
    fading.current = false; window.clearTimeout(foldTimer.current);
    try {
      await invoke("status_expanded", { expanded: true, peek: false, glance: isGlance(value) });
      setFromCrown(true); setCrown(false);
    } catch (e) { setError(String(e)); }
  }
  async function setReading(value: boolean) {
    if (resizing) return;
    window.clearTimeout(peekTimer.current);
    if (value) { fading.current = false; window.clearTimeout(foldTimer.current); }
    setResizing(true);
    // The window cannot grow smoothly, so the card does: it fades as the window jumps, then
    // grows in from the icon's corner (or settles back into the small card).
    setMorph("out");
    await new Promise(done => window.setTimeout(done, reducedMotion() ? 0 : MORPH_OUT_MS));
    try {
      await invoke("status_expanded", { expanded: true, peek: false, reader: value, glance: !value && !!current.current && isGlance(current.current) });
      setReader(value); setPeek(false); setExpanded(true);
    } catch (e) { setError(String(e)); }
    finally {
      setResizing(false);
      setMorph(value ? "grow" : "shrink");
      window.clearTimeout(morphTimer.current);
      morphTimer.current = window.setTimeout(() => setMorph(null), 700);
    }
  }
  useEffect(() => {
    if (!reader) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); void setReading(false); }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [reader, resizing]);
  async function openMissed(item: Reminder) {
    opening.current = true;
    try { await invoke("show_reminder_overlay", { reminder: item }); setMissed(m => m.filter(r => r.id !== item.id)); }
    catch (e) { opening.current = false; setError(String(e)); }
  }
  async function clearMissed() {
    setBusy(true);
    try { await Promise.all(missed.map(r => api.dismissReminder(r.id))); setMissed([]); void expand(true); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not clear them."); }
    finally { setBusy(false); }
  }
  // Folded into the icon, the page must be the icon's size; if it was left larger (the icon would
  // be drawn outside its window and vanish), ask for the size again.
  useEffect(() => {
    // Let me drive keeps its one card size: shrinking it to the icon here, then growing it back
    // on the next look, resized the window over and over while the person used the browser.
    if (expanded || driving) return;
    const timer = window.setTimeout(() => { if (window.innerWidth > 90 || window.innerHeight > 90) void invoke("status_expanded", { expanded: false, peek: false }).catch(() => undefined); }, 600);
    return () => window.clearTimeout(timer);
  }, [expanded, driving]);
  // The pill goes back into the icon unless the pointer is on it.
  const hide = useRef(() => {});
  hide.current = () => { if (peek && !overPill.current) void expand(false); };
  async function dismiss() {
    if (!reminder) return;
    setBusy(true);
    try { if (!reminder.preview) await api.dismissReminder(reminder.id); await invoke("close_reminder_overlay"); }
    catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  // Opens Mavo on this Crew: the main window picks the Crew up from shared storage.
  async function openCrewById(id: string) {
    try { localStorage.setItem(OPEN_CREW, JSON.stringify({ id, at: Date.now() })); } catch { /* Mavo still opens */ }
    try { await invoke("show_main", { activity: true }); } catch (e) { setError(String(e)); }
  }
  async function openPage(page: string) {
    try { localStorage.setItem(OPEN_PAGE, JSON.stringify({ page, at: Date.now() })); } catch { /* Mavo still opens */ }
    try { await invoke("show_main", { activity: false }); } catch (e) { setError(String(e)); }
  }
  async function askMavo(text: string) {
    try { localStorage.setItem(OPEN_ASK, JSON.stringify({ text, at: Date.now() })); } catch { /* Mavo still opens */ }
    try { await invoke("show_main", { activity: false }); } catch (e) { setError(String(e)); }
  }
  async function openCrew() {
    if (!reminder?.crew_id) return;
    try { localStorage.setItem(OPEN_CREW, JSON.stringify({ id: reminder.crew_id, at: Date.now() })); } catch { /* Mavo still opens */ }
    try { await invoke("show_main", { activity: true }); } catch (e) { setError(String(e)); }
  }

  // Hover opens the menu after a breath, and leaving closes it after a longer one, so passing over
  // the icon does not flicker it and a slip off the edge does not lose it.
  function enter() {
    window.clearTimeout(leaveTimer.current);
    window.clearTimeout(hoverTimer.current);
    if (!expanded && !reminder && !driving && !pointer.current?.dragged) hoverTimer.current = window.setTimeout(() => void expand(true), 200);
  }
  function leave() {
    window.clearTimeout(hoverTimer.current);
    window.clearTimeout(leaveTimer.current);
    if (expanded && !pinned && !reminder && !driving) leaveTimer.current = window.setTimeout(() => void expand(false), 500);
  }
  // The icon swaps its own elements when the menu opens, so also listen to the window itself: the
  // pointer leaving the window always closes an unpinned menu.
  const hover = useRef({ enter, leave });
  hover.current = { enter, leave };
  useEffect(() => {
    const root = document.documentElement;
    const inside = () => hover.current.enter();
    const outside = () => hover.current.leave();
    root.addEventListener("mouseenter", inside);
    root.addEventListener("mouseleave", outside);
    return () => { root.removeEventListener("mouseenter", inside); root.removeEventListener("mouseleave", outside); window.clearTimeout(hoverTimer.current); window.clearTimeout(leaveTimer.current); };
  }, []);
  // The browser does not always say the pointer left (the window resized under it, or it left
  // fast over the see-through edge), and an open menu was left hanging on the desktop. While
  // a menu is open and not pinned, look where the pointer really is; outside the window twice
  // in a row (about half a second) and it folds away.
  useEffect(() => {
    if (!expanded || pinned || reminder || driving) return;
    let away = 0, active = true;
    const look = async () => {
      try {
        const win = getCurrentWindow();
        const [at, pos, size] = await Promise.all([cursorPosition(), win.outerPosition(), win.outerSize()]);
        const outside = at.x < pos.x || at.y < pos.y || at.x > pos.x + size.width || at.y > pos.y + size.height;
        away = outside ? away + 1 : 0;
        if (active && away >= 2) void expand(false);
      } catch { /* not in the desktop app (a preview): the pointer events still close it */ }
    };
    const timer = window.setInterval(() => void look(), 250);
    return () => { active = false; window.clearInterval(timer); };
  }, [expanded, pinned, reminder, driving]);
  // A pinned menu folds away like any menu: a click somewhere else, or Esc.
  useEffect(() => {
    if (!expanded || reminder) return;
    const blur = () => void expand(false);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") void expand(false); };
    window.addEventListener("blur", blur);
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("blur", blur); window.removeEventListener("keydown", key); };
  }, [expanded, reminder]);

  const working = status?.working ?? [];
  const orbState = reminder ? "attention" : error ? "offline" : status?.paused ? "paused" : working.length ? "working" : (status?.running ?? 0) > 0 ? "running" : "idle";
  const minutes = Math.ceil(seconds / 60);
  const orb = <button className="status-orb" data-state={orbState} data-muted={muted}
    aria-label={muted ? `Mavo · muted, ${minutes} min left` : reminder ? "Mavo status · unread update" : "Mavo status"}
    title={muted ? `Muted · ${countdown(seconds)} left` : reminder ? "New Crew update" : missed.length ? `${missed.length} missed` : error ? "Mavo is reconnecting" : status?.paused ? "Mavo · paused" : working.length ? `${working.join(", ")} working` : "Mavo is running"}
    onPointerDown={e => { pointer.current = { x: e.screenX, y: e.screenY, dragged: false }; }}
    onPointerMove={e => { const start = pointer.current; if (start && e.buttons === 1 && !start.dragged && Math.hypot(e.screenX - start.x, e.screenY - start.y) > 5) { start.dragged = true; window.clearTimeout(hoverTimer.current); void getCurrentWindow().startDragging().catch(err => setError(String(err))); } }}
    onClick={() => { if (!pointer.current?.dragged) { if (expanded && pinned) void expand(false); else { setPinned(true); if (!expanded) void expand(true); } } pointer.current = null; }}>
    <MavoMark /><span className="orb-dot" />{muted ? <span className="orb-badge" aria-hidden="true">{minutes}m</span>
      : missed.length > 0 && !reminder ? <span className="orb-badge orb-missed" aria-hidden="true">{missed.length > 9 ? "9+" : missed.length}</span> : null}
  </button>;

  if (expanded && showCreate && !reminder) return <div className="orb-menu-stage qc-stage" onPointerEnter={enter} onPointerLeave={leave}>
    <QuickCreate onBack={() => void expand(true)} onOpen={id => { void openCrewById(id); void expand(false); }} />
    <div className="orb-foot"><span /><div className="orb-slot">{orb}</div></div>
  </div>;
  if (expanded && showCrew && !reminder) return <div className="orb-menu-stage" onPointerEnter={() => { enter(); readHere(); }} onPointerLeave={leave}>
    <CrewQuickList onBack={() => void expand(true)} onOpen={crew => void openCrewById(crew.id)} />
    <div className="orb-foot"><span /><div className="orb-slot">{orb}</div></div>
  </div>;

  if (expanded && showMissed && !reminder) return <div className="orb-menu-stage" onPointerEnter={() => { enter(); readHere(); }} onPointerLeave={leave}>
    <MissedList items={missed} busy={busy} error={error} onBack={() => void expand(true)} onClear={() => void clearMissed()} onOpen={item => void openMissed(item)} />
    <div className="orb-foot"><span /><div className="orb-slot">{orb}</div></div>
  </div>;

  if (driving && !reminder) return <div className="drive-stage"><DriveBot key={driving.crew_id} driving={driving} onHold={() => { holding.current = true; }} onDone={stopDriving} /></div>;

  if (!expanded) return <div className="orb-stage" onPointerEnter={enter} onPointerLeave={leave}>{orb}</div>;

  if (reminder && peek) return <div className="pill-stage">
    <button className="pill" aria-label={`${reminder.crew_name}: ${firstLine(reminder.message)}. Open`}
      onPointerEnter={() => { overPill.current = true; window.clearTimeout(peekTimer.current); }}
      onPointerLeave={() => { overPill.current = false; window.clearTimeout(peekTimer.current); peekTimer.current = window.setTimeout(() => hide.current(), 2500); }}
      onClick={() => void expand(true)}>
      <span className="pill-mark"><MavoMark /></span>
      <span className="pill-text"><b>{reminder.crew_name}</b><span>{firstLine(reminder.message)}</span></span>
      <span className="pill-time">{ago(reminder.scheduled_for)}</span>
    </button>
  </div>;

  if (reminder && crown) return <CrownAlert reminder={reminder} foldKey={foldKey}
    foldMs={fading.current ? foldFor : null}
    onOpen={() => void openFromCrown()} onDismiss={() => void dismiss()}
    onHold={() => { overToast.current = true; window.clearTimeout(foldTimer.current); }}
    onRelease={() => { overToast.current = false; setFoldFor(FOLD_AGAIN_MS); setFoldKey(k => k + 1); armFold(FOLD_AGAIN_MS); }} />;

  if (reminder) return <div className="toast-stage" data-reader={reader} data-morph={morph ?? undefined} data-corner={fromCrown && !reader ? "top-center" : corner()}
    onPointerEnter={() => { overToast.current = true; window.clearTimeout(foldTimer.current); readHere(); }}
    onPointerLeave={() => { overToast.current = false; armFold(FOLD_AGAIN_MS); }}><section className="toast-shell">
    <DesktopUpdateCard key={reminder.id} reminder={reminder} busy={busy} onDismiss={() => void dismiss()} onClose={() => void expand(false)} onOpen={() => void openCrew()} onSetupTelegram={() => void openPage("resources")} onAskMavo={text => void askMavo(text)}
      fullScreen={reader} resizing={resizing} onToggleFullScreen={() => void setReading(!reader)} />
    {(voice === "unavailable" || error) && <p role="alert" className="toast-error">{error ?? "Voice unavailable. Check Windows voices."}</p>}
  </section></div>;

  const tone = error ? "off" : muted || status?.paused ? "warn" : working.length ? "busy" : (status?.running ?? 0) > 0 ? "good" : "off";
  const headline = error ? "Reconnecting…" : muted ? `Muted · ${countdown(seconds)}` : status?.paused ? "Paused"
    : working.length === 1 ? `${working[0]} is working` : working.length ? `${working.length} working` : `${status?.running ?? 0} running`;
  return <div className="orb-menu-stage" onPointerEnter={enter} onPointerLeave={leave}>
    <OrbMenu headline={headline} tone={tone} running={status?.running ?? 0} missed={missed.length} pending={muted ? 0 : status?.pending ?? 0}
      needs={status?.needs} muted={muted} confirmQuit={confirmQuit}
      onOpen={() => { void invoke("show_main", { activity: false }); void expand(false); }}
      onAgents={() => void expand(true, "list")}
      onNew={() => void expand(true, "create")}
      onMissed={() => void expand(true, true)}
      onAttention={() => void expand(true, "list")}
      onNeed={id => { void openCrewById(id); void expand(false); }}
      onMute={mute} onUnmute={unmute} onAskQuit={setConfirmQuit} onQuit={() => void invoke("quit_mavo")} />
    <div className="orb-foot">
      <span />
      <div className="orb-slot">{orb}</div>
    </div>
  </div>;
}

/** The desktop menu: where things stand, then one row per thing to do. Quiet rows, not buttons;
 *  only quitting asks twice. */
export function OrbMenu({ headline, tone, running, missed, pending, needs = [], muted, confirmQuit, onOpen, onNew, onAgents, onMissed, onAttention, onNeed, onMute, onUnmute, onAskQuit, onQuit }: {
  headline: string; tone: "good" | "busy" | "warn" | "off"; running: number; missed: number; pending: number; muted: boolean; confirmQuit: boolean;
  /** The agents waiting for the person, with why. */
  needs?: { id: string; name: string; reason: string }[];
  onOpen: () => void; onAgents: () => void; onMissed: () => void;
  /** Make an agent here, without opening Mavo. */
  onNew?: () => void;
  /** Several agents need you: show them (the agents list puts them first, with why). */
  onAttention: () => void;
  /** Open this agent in Mavo. */
  onNeed: (id: string) => void;
  onMute: (minutes: number) => void; onUnmute: () => void; onAskQuit: (ask: boolean) => void; onQuit: () => void;
}) {
  return <section className="surface orb-menu dmenu" aria-label="Mavo menu">
    <header className="dmenu-head">
      <span className="dmenu-title">Mavo</span>
      <span role="status" className="dmenu-status" data-tone={tone} title={headline}><i /><span className="dmenu-status-text">{headline}</span></span>
    </header>
    <div className="dmenu-rows">
      {onNew && <button className="dmenu-row" onClick={onNew}><Plus size={15} aria-hidden="true" /><span>New agent</span></button>}
      <button className="dmenu-row" onClick={onOpen}><ArrowUpRight size={15} aria-hidden="true" /><span>Open Mavo</span></button>
      <button className="dmenu-row" onClick={onAgents}><Bot size={15} aria-hidden="true" /><span>Agents</span>{running > 0 && <em>{running}</em>}<ChevronRight size={14} className="dmenu-chev" aria-hidden="true" /></button>
      {missed > 0 && <button className="dmenu-row" onClick={onMissed}><BellDot size={15} aria-hidden="true" /><span>Missed</span><em>{missed}</em><ChevronRight size={14} className="dmenu-chev" aria-hidden="true" /></button>}
      {pending === 1 && needs[0]
        // One agent waiting: say which and why; the row opens it in Mavo, where it can be answered.
        ? <button className="dmenu-row dmenu-need" data-tone="warn" onClick={() => onNeed(needs[0].id)} title={`${needs[0].name}: ${needs[0].reason}`}>
            <CircleAlert size={15} aria-hidden="true" /><span><b>{needs[0].name} needs you</b><small>{needs[0].reason}</small></span><ChevronRight size={14} className="dmenu-chev" aria-hidden="true" /></button>
        : pending > 0 && <button className="dmenu-row" data-tone="warn" onClick={onAttention}><CircleAlert size={15} aria-hidden="true" /><span>{pending} agents need you</span><ChevronRight size={14} className="dmenu-chev" aria-hidden="true" /></button>}
    </div>
    <div className="dmenu-sep" />
    {muted
      ? <div className="dmenu-mute"><BellOff size={15} aria-hidden="true" /><span>Alerts muted</span><button className="dmenu-pill" onClick={onUnmute}>Unmute</button></div>
      : <div className="dmenu-mute" role="group" aria-label="Mute for"><BellOff size={15} aria-hidden="true" /><span>Mute</span>
          <div className="dmenu-seg">{MUTE_CHOICES.map(c => <button key={c.minutes} type="button" onClick={() => onMute(c.minutes)}>{c.label.replace(" hour", " h")}</button>)}</div></div>}
    <div className="dmenu-sep" />
    {confirmQuit
      ? <div className="dmenu-confirm"><span>Stop every agent?</span><button className="dmenu-pill" onClick={() => onAskQuit(false)}>Cancel</button><button className="dmenu-pill" data-tone="bad" onClick={onQuit}>Quit</button></div>
      : <button className="dmenu-row dmenu-quit" onClick={() => onAskQuit(true)}><Power size={15} aria-hidden="true" /><span>Quit Mavo</span></button>}
  </section>;
}
