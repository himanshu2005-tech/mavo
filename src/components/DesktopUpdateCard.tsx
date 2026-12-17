import { Maximize2, MessageCircle, Minimize2, Send, X } from "lucide-react";
import { AlertVoice } from "./AlertVoice";
import { useEffect, useState } from "react";
import { api, reminderPicture } from "../lib/api";
import type { TelegramStatus } from "../types";
import type { Reminder } from "../types";
import { localTimestamp, parseTime } from "../lib/time";
import { CrewAsk } from "./CrewAsk";
import { TaskAnswer } from "./TaskAnswer";
import { AlertAnswer, actionOf, isAgentQuestion } from "./AlertAnswer";
import { AlertChange } from "./WaitingChanges";
import { Report, ReportGlance, glanceOf } from "./Report";
import { ActionLog, isActionLog } from "./ActionLog";
import { plainText } from "../lib/plainWords";
import { PermissionRequestCard } from "./PermissionRequestCard";

/** "now", "4m", "2h", or the time: how long ago, at a glance. The server's times are UTC, often
 *  without a zone; read as local time they were 5½ hours off in India ("5h" on a fresh update). */
export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.floor((now - parseTime(iso).getTime()) / 60000);
  if (!Number.isFinite(minutes) || minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 12 * 60) return `${Math.floor(minutes / 60)}h`;
  return localTimestamp(iso);
}

/** Whether an alert waits on the person: a change for their OK, a question, a permission. These
 *  stay until answered and carry a red edge; everything else is routine and may fold away. */
export function needsYou(reminder: Reminder): boolean {
  return !!reminder.waiting?.length || !!reminder.choices?.length || reminder.kind === "question"
    || reminder.kind === "permission" || reminder.kind === "approval" || (!!reminder.task_run_id && !!reminder.task_step_id);
}

/** A routine update whose report is too long for the corner: shown as a glance, read in full on
 *  "Read all" or in Mavo. */
export function isGlance(reminder: Reminder): boolean {
  return reminder.kind === "crew_update" && !reminder.preview && !needsYou(reminder) && glanceOf(reminder.message).long;
}

/** What a Crew has to tell you, on the desktop: who, when, the news itself, and a way to ask
 *  about it without opening anything. */
/** An alert's last line "Picture: <path>" names a picture shown with it (Mavo's own line): the
 *  words without it, and whether there is one. */
export function withoutPicture(message: string): [string, boolean] {
  const lines = message.trimEnd().split(/\r?\n/);
  if (!lines[lines.length - 1]?.startsWith("Picture: ")) return [message, false];
  return [lines.slice(0, -1).join("\n").trimEnd(), true];
}

/** The picture itself (a payment QR code, a page), loaded from Mavo with its own token. */
function AlertPicture({ id }: { id: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null;
    void reminderPicture(id).then(u => { made = u; setUrl(u); });
    return () => { if (made) URL.revokeObjectURL(made); };
  }, [id]);
  return url ? <img className="alert-picture" src={url} alt="The picture Mavo sent with this update" /> : null;
}

export function DesktopUpdateCard({ reminder, busy, onDismiss, onOpen, onClose, fullScreen = false, onToggleFullScreen, resizing = false, onSetupTelegram, onAskMavo }: {
  reminder: Reminder; busy: boolean; onDismiss: () => void; onOpen: () => void; onClose?: () => void;
  /** Older callers' read-aloud; the alert reads itself now (AlertVoice). */ onSpeak?: () => void;
  /** A reply to one of Mavo's own alerts: sent to Mavo's chat (there is no agent to ask). */ onAskMavo?: (text: string) => void;
  /** Opens Telegram's setup in Mavo: offered on the alert while it is not set up. */ onSetupTelegram?: () => void;
  fullScreen?: boolean; onToggleFullScreen?: () => void; resizing?: boolean;
}) {
  const [shown, hasPicture] = withoutPicture(reminder.message);
  const update = reminder.kind === "crew_update" && !reminder.preview;
  const [asking, setAsking] = useState(false);
  // Its changes waiting for an OK, each a card with its own buttons; gone once answered.
  const [answered, setAnswered] = useState<string[]>([]);
  const waiting = (reminder.waiting ?? []).filter(id => !answered.includes(id));
  // A one-time task's question is answered right here, to that task; it is not a Crew to ask.
  // A waiting change or a crew agent's question is answered on the alert itself; a one-time
  // task's question goes to its step. An approval once showed the task box ("already answered").
  const permission = reminder.kind === 'permission' && reminder.task_step_id?.startsWith('permission:') ? reminder.task_step_id.slice(11) : null;
  const answerable = !!actionOf(reminder) || isAgentQuestion(reminder);
  // An alert carrying a change to approve is answered by that change's buttons, never by a reply box.
  const question = !permission && !answerable && !(reminder.waiting?.length) && !!reminder.task_run_id && !!reminder.task_step_id;
  const fromTask = !!reminder.task_run_id;
  const canAsk = update && !!reminder.crew_id && !fromTask;
  const glance = !fullScreen && !!onToggleFullScreen && isGlance(reminder); // never without "Read all"
  return <div className="toast" data-kind={update ? "update" : "reminder"} data-answerable={answerable || question || undefined}
    data-needs={waiting.length > 0 || answerable || question || !!permission ? "you" : undefined} data-glance={glance || undefined} aria-label={`From ${reminder.crew_name}`}>
    <header className="toast-head">
      <span className="toast-dot" aria-hidden="true" />
      <h1 className="toast-name">{reminder.crew_name}</h1>
      <time className="toast-time" dateTime={reminder.scheduled_for}>{reminder.preview ? "Preview" : ago(reminder.scheduled_for)}</time>
      {onToggleFullScreen && <button className="toast-resize" aria-label={fullScreen ? "Restore notification size" : "Full screen"}
        title={fullScreen ? "Restore size (Esc)" : "Full screen"} aria-pressed={fullScreen} disabled={resizing} onClick={onToggleFullScreen}>
        {fullScreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
      </button>}
      {onClose && <button className="toast-x" aria-label="Close" onClick={onClose}><X size={13} /></button>}
    </header>
    <div className="toast-body" role="region" aria-label="Notification contents" tabIndex={0}>
      {/* A question can carry its run's report too ("I found 4 events… Confirm these additions?"):
          drawn as a report, never as raw text. */}
      {permission ? <PermissionRequestCard id={permission} onResolved={onDismiss} /> : isActionLog(shown) ? <ActionLog text={shown} /> : glance ? <ReportGlance text={shown} /> : update || isAgentQuestion(reminder) ? <Report compact={!fullScreen} truncate={false} text={shown} /> : <p className="toast-text">{plainText(shown)}</p>}
      {hasPicture && <AlertPicture id={reminder.id} />}
      {waiting.length > 0 && <div className="alert-changes" aria-label="Waiting for your OK">
        {!reminder.message.startsWith("Approve or decline:") && <p className="alert-changes-head">Waiting for your OK</p>}
        {waiting.map(id => <AlertChange key={id} actionId={id} onAnswered={() => setAnswered(prev => [...prev, id])} />)}
      </div>}
      {canAsk && asking && (reminder.from_mavo
        ? <MavoAsk onSend={text => { onAskMavo?.(text); }} />
        : <CrewAsk compact autoFocus crewId={reminder.crew_id} name={reminder.crew_name} />)}
      {question && <TaskAnswer runId={reminder.task_run_id!} stepId={reminder.task_step_id!} onAnswered={onDismiss} />}
      {answerable && <AlertAnswer reminder={reminder} onAnswered={onDismiss} />}
    </div>
    <footer className="toast-foot">
      {glance && onToggleFullScreen && <button className="toast-chip toast-read" disabled={resizing} onClick={onToggleFullScreen}>Read all</button>}
      {canAsk && !asking && <button className="toast-chip" onClick={() => setAsking(true)}><MessageCircle size={13} />Ask</button>}
      {!reminder.preview && reminder.crew_id && !fromTask && !reminder.from_mavo && <button className="toast-chip" disabled={busy} onClick={onOpen}>Open</button>}
      <AlertVoice text={shown} />
      {onSetupTelegram && !reminder.preview && <TelegramMark onSetup={onSetupTelegram} />}
      {/* Closing a question or a change is never an answer: "Later" only hides it. */}
      {answerable ? onClose && <button className="toast-chip" disabled={busy} onClick={onClose}>Later</button>
        : <button className="toast-done" disabled={busy} onClick={onDismiss}>Done</button>}
    </footer>
  </div>;
}

// Read once in a while, not for every alert: Telegram is rarely changed.
let telegramSeen: { at: number; status: TelegramStatus | null } | null = null;

/** On an alert: that it also went to Telegram, or a quiet button to set Telegram up. */
export function TelegramMark({ onSetup, initial }: { onSetup: () => void; initial?: TelegramStatus | null }) {
  const fresh = telegramSeen && Date.now() - telegramSeen.at < 60_000 ? telegramSeen.status : undefined;
  const [status, setStatus] = useState<TelegramStatus | null | undefined>(initial ?? fresh);
  useEffect(() => {
    if (status !== undefined) return;
    let live = true;
    void api.telegram().then(s => { telegramSeen = { at: Date.now(), status: s }; if (live) setStatus(s); })
      .catch(() => { if (live) setStatus(null); });
    return () => { live = false; };
  }, [status]);
  if (!status) return null;  // unknown (Mavo still starting): say nothing
  if (status.linked && status.alerts) return <span className="toast-tg" title={`Also sent to @${status.bot_username} on Telegram`}><Send size={12} />On Telegram</span>;
  return <button type="button" className="toast-chip toast-tg-setup" title="Get your alerts on Telegram too" onClick={onSetup}><Send size={12} />{status.linked ? "Telegram is off" : "Set up Telegram"}</button>;
}

/** Asking Mavo from one of its own alerts: what is typed opens in Mavo's chat, sent as typed. */
function MavoAsk({ onSend }: { onSend: (text: string) => void }) {
  const [text, setText] = useState("");
  const [sent, setSent] = useState(false);
  if (sent) return <p className="toast-text" role="status">Sent to Mavo. It opens in the chat.</p>;
  const send = () => { const t = text.trim(); if (!t) return; setSent(true); onSend(t); };
  return <form className="ask-box mavo-ask" onSubmit={e => { e.preventDefault(); send(); }}>
    <textarea autoFocus rows={1} maxLength={4000} value={text} placeholder="Ask Mavo" aria-label="Ask Mavo"
      onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
    <button type="submit" className="btn-primary" aria-label="Send" disabled={!text.trim()}><Send size={14} /></button>
  </form>;
}
