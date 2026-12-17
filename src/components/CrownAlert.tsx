import { Bell, X } from "lucide-react";
import type { Reminder } from "../types";
import { spokenText } from "../lib/reportFormat";
import { isActionLog } from "./ActionLog";
import { oneLine } from "../lib/oneLine";
import { ago, needsYou } from "./DesktopUpdateCard";
import "../crown.css";

/** The first thing an update says, as one plain line (no LaTeX, links said as "a link"). */
export function crownLine(message: string): string {
  if (isActionLog(message)) return oneLine(message).slice(0, 180);  // a step log, in words
  const line = message.split(/\r?\n/).map(l => l.trim()).find(l => l && !/^(#|note:|\\(begin|end|section))/i.test(l)) ?? message;
  // A link shows its own words on screen ("Open"), not the spoken "a link".
  const shown = line.replace(/^([-*•]|\d+[.)]|\\item)\s+/, "").replace(/\\href\{[^}]*\}\{([^}]*)\}/g, "$1").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
  return spokenText(shown).slice(0, 180);
}

/** An arriving alert, at the top middle of the screen like a crown: a wide, short bar that drops
 *  in, says who and what in one line, and opens into the full card. A routine one shows how long
 *  it stays (a line running out along its foot); one that needs the person glows until opened. */
export function CrownAlert({ reminder, foldMs, foldKey, onOpen, onDismiss, onHold, onRelease }: {
  reminder: Reminder;
  /** How long a routine alert stays out; null for one that waits for the person. */
  foldMs: number | null;
  /** Changes when the stay starts again (the pointer left it), so the line runs again. */
  foldKey: number;
  onOpen: () => void; onDismiss: () => void; onHold: () => void; onRelease: () => void;
}) {
  const needs = needsYou(reminder);
  const line = crownLine(reminder.message);
  return <div className="crown-stage" onPointerEnter={onHold} onPointerLeave={onRelease}>
    <section className="crown" data-needs={needs || undefined} aria-live="polite">
      <button className="crown-main" onClick={onOpen} aria-label={`${reminder.crew_name}: ${line}. Open`}>
        <span className="crown-mark" aria-hidden="true"><Bell size={19} strokeWidth={1.8} /></span>
        <span className="crown-text">
          <span className="crown-who"><b>{reminder.crew_name}</b>{needs && <em>Needs you</em>}<time dateTime={reminder.scheduled_for}>{ago(reminder.scheduled_for)}</time></span>
          <span className="crown-line" title={line}>{line}</span>
        </span>
        <span className="crown-open" aria-hidden="true">{needs ? "Review" : "Open"}</span>
      </button>
      <button className="crown-close" aria-label="Dismiss" onClick={onDismiss}><X size={14} aria-hidden="true" /></button>
      {foldMs !== null && <i key={foldKey} className="crown-timer" style={{ animationDuration: `${foldMs}ms` }} aria-hidden="true" />}
    </section>
  </div>;
}
