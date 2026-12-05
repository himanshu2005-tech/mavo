import { useState } from "react";
import { Check, Clock3, Mail, Reply, X } from "lucide-react";

export interface MailLetter { to?: string; subject?: string; body?: string; reply?: boolean; attachments?: string[] }
export type MailState = "waiting" | "sending" | "sent" | "failed" | "declined" | "draft";

const STATE: Record<MailState, { label: string; Icon: typeof Check }> = {
  waiting: { label: "Waiting for your OK", Icon: Clock3 },
  sending: { label: "Sending", Icon: Clock3 },
  sent: { label: "Sent", Icon: Check },
  failed: { label: "Not sent", Icon: X },
  declined: { label: "Not sent", Icon: X },
  draft: { label: "Draft", Icon: Mail },
};

/** An email action's letter, from its arguments; null for anything that is not an email. */
export function letterOf(operation: string | undefined, args: Record<string, unknown> | undefined | null): MailLetter | null {
  if (!operation || !/^gmail\.(send|draft|reply)$/.test(operation) || !args) return null;
  const text = (v: unknown) => (typeof v === "string" ? v : Array.isArray(v) ? v.join(", ") : "").trim();
  const subject = text(args.subject);
  return {
    to: text(args.to) || undefined,
    subject: subject || undefined,
    body: text(args.body) || undefined,
    reply: !!(args.thread_id || args.in_reply_to) || /^\s*re\s*:/i.test(subject),
    attachments: Array.isArray(args.attachments) ? args.attachments.map(String) : undefined,
  };
}

/** An action's status, as an email's. */
export function mailState(status: string | undefined): MailState {
  if (status === "completed" || status === "done") return "sent";
  if (status === "failed" || status === "refused") return "failed";
  if (status === "rejected" || status === "declined" || status === "cancelled") return "declined";
  if (status === "running" || status === "approved") return "sending";
  return "waiting";
}

/** An email Mavo writes, drawn as one: a coloured spine, who it is to, its subject, the opening
 *  of the message (all of it on a click), and where it stands. `compact` is the one-line form a
 *  run's steps use. */
export function MailCard({ letter, state = "waiting", compact = false, note }: { letter: MailLetter; state?: MailState; compact?: boolean; note?: string | null }) {
  const [open, setOpen] = useState(false);
  const { label, Icon } = STATE[state];
  const body = letter.body ?? "";
  const long = body.length > 220 || body.split("\n").length > 4;
  const Kind = letter.reply ? Reply : Mail;
  return <article className="mail-card" data-state={state} data-compact={compact || undefined} aria-label={`${letter.reply ? "Reply" : "Email"}${letter.subject ? `: ${letter.subject}` : ""}`}>
    <header className="mail-head">
      <span className="mail-icon" aria-hidden="true"><Kind size={13} /></span>
      <span className="mail-kind">{letter.reply ? "Reply" : "Email"}</span>
      <span className="mail-state"><Icon size={11} aria-hidden="true" />{label}</span>
    </header>
    {letter.subject && <p className="mail-subject">{letter.subject}</p>}
    {compact && letter.to && <p className="mail-to">To {letter.to}</p>}
    {!compact && <dl className="mail-fields">
      {letter.to && <div><dt>To</dt><dd>{letter.to}</dd></div>}
      <div><dt>From</dt><dd>You, through Mavo</dd></div>
    </dl>}
    {!compact && body && <div className="mail-body" data-open={open || !long || undefined}>
      <p>{body}</p>
      {long && <button type="button" className="mail-more" onClick={() => setOpen(o => !o)}>{open ? "Show less" : "Show the whole email"}</button>}
    </div>}
    {!compact && !!letter.attachments?.length && <p className="mail-attach">Attached: {letter.attachments.join(", ")}</p>}
    {note && <p className="mail-note">{note}</p>}
  </article>;
}
