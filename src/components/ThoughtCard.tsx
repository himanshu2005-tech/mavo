import { actionName } from "../lib/plainWords";
import { Bell, CalendarPlus, Check, CalendarSearch, CalendarX, Compass, Eye, Globe, Keyboard, ListChecks, Mail, MousePointerClick, Search, Send, Wrench } from "lucide-react";
import { MailCard, type MailLetter } from "./MailCard";
import type { LucideIcon } from "lucide-react";
import type { Thought } from "../types";
import { ActionCorrection } from './ActionCorrection';
import { ReportLink } from './Report';

const TOOLS: Record<string, [string, LucideIcon]> = {
  'plan.update': ['Adjust approach', Compass],
  'gmail.search': ['Search mail', Search], 'gmail.get': ['Read mail', Mail], 'gmail.thread': ['Read conversation', Mail],
  'calendar.search': ['Read calendar dates', CalendarSearch], 'calendar.get': ['Read event', CalendarSearch],
  'tasks.search': ['Find tasks', ListChecks], 'tasks.get': ['Read task', ListChecks],
  "gmail.send": ["Reply", Send], "gmail.draft": ["Draft", Mail],
  "calendar.create": ["Book", CalendarPlus], "calendar.invite": ["Invite", CalendarPlus], "calendar.update": ["Move", CalendarPlus], "calendar.delete": ["Remove", CalendarX],
  "find_free_times": ["Check calendar", CalendarSearch], "tasks.create": ["Add task", ListChecks], "ask_you": ["Ask you", Bell],
  "browser.open": ["Open", Globe], "browser.navigate": ["Go to", Compass], "browser.read": ["Read", Eye], "browser.fetch": ["Read", Eye], "browser.search": ["Search", Search],
  "browser.click": ["Click", MousePointerClick], "browser.fill": ["Type", Keyboard], "browser.select": ["Pick", MousePointerClick], "browser.press": ["Press", Keyboard],
  "gmail.mark_read": ["Mark read", Mail], "gmail.archive": ["Archive email", Mail], "gmail.trash": ["Trash email", Mail], "gmail.mark_unread": ["Mark unread", Mail], "gmail.star": ["Star email", Mail], "gmail.unstar": ["Remove star", Mail], "gmail.to_inbox": ["Back to inbox", Mail],
  "collect.compare": ["Compare with last check", ListChecks], "collect.write": ["Write the report", Wrench],
  "tasks.update": ["Edit task", ListChecks], "tasks.complete": ["Complete task", ListChecks], "tasks.delete": ["Delete task", ListChecks],
};
/** Steps that only look: their card says what they saw, not "Done". */
const LOOKS = new Set(["find_free_times", "browser.open", "browser.navigate", "browser.read", "browser.fetch", "browser.search", 'plan.update', 'collect.compare', 'collect.write', 'gmail.search','gmail.get','gmail.thread','calendar.search','calendar.get','tasks.search','tasks.get']);
const WORDS: Record<string, string> = { done: "Done", waiting: "Waiting for your OK", refused: "Refused", asked: "Asked you", failed: "Didn't work" };

/** "en.wikipedia.org": where a result is, as a person reads it. */
const siteOf = (url: string) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } };

export const toolTitle = (t: Thought) => TOOLS[t.tool ?? ""]?.[0] || (t.tool ? actionName(t.tool) : "") || t.about || t.text || "Action";

/** Whether a step of thinking is an action, drawn as a card. */
export const isCard = (t: Thought) => !!t.tool && (t.tool in TOOLS || /^[a-z]+\.[a-z_]+$/.test(t.tool));

/** A run step's line about an email ("To Ravi: Friday works.") as a letter: who and what. */
export function letterFromAbout(about?: string): MailLetter {
  const m = /^\s*to\s+([^:]{1,80}):\s*(.+)$/is.exec(about ?? "");
  const subject = (m ? m[2] : about ?? "").trim() || undefined;
  return { to: m?.[1].trim(), subject, reply: /^\s*re\s*:/i.test(subject ?? "") };
}

/** One action as it happened: what it was, what it was about, and how it ended (with why, when
 *  it was refused). */
export function ThoughtCard({ thought }: { thought: Thought }) {
  const tool = thought.tool ?? "";
  const [name, Icon] = TOOLS[tool] ?? [tool.replaceAll(".", " · ").replaceAll("_", " ") || "Tool", Wrench];
  const outcome = thought.outcome ?? "done";
  const checked = LOOKS.has(thought.tool!) && (thought.outcome ?? "done") === "done";
  if (tool === "gmail.send" || tool === "gmail.draft") return <MailCard compact
    letter={letterFromAbout(thought.about)}
    state={tool === "gmail.draft" && outcome === "done" ? "draft" : outcome === "done" ? "sent" : outcome === "waiting" || outcome === "asked" ? "waiting" : outcome === "running" ? "sending" : "failed"}
    note={outcome === "refused" || outcome === "failed" ? thought.result?.replace(/^refused:\s*/i, "") : null} />;
  return <div className="act-card" data-outcome={outcome}>
    <span className="act-ico" aria-hidden="true"><Icon size={13} /></span>
    <div className="act-body">
      <p className="act-head"><b>{name}</b>{!checked && <span className="act-state">{WORDS[outcome] ?? outcome}</span>}</p>
      {thought.about && <p className="act-about">{thought.about}</p>}
      {thought.links?.length ? <details className="act-links">
        <summary className="act-why">{thought.result}</summary>
        <ol>{thought.links.map(link => <li key={link.url} data-read={link.read ? "true" : undefined}>
          <span className="act-link-mark" aria-label={link.read ? "Read" : "Not read"} title={link.read ? "Mavo read this page" : "Not read"}>{link.read ? <Check size={11} /> : null}</span>
          <ReportLink url={link.url} label={link.title || link.url} /><small>{siteOf(link.url)}</small></li>)}</ol>
      </details>
        : (checked || outcome === "refused" || outcome === "failed" || (outcome === "asked" && LOOKS.has(thought.tool!))) && thought.result && <p className="act-why">{thought.result.replace(/^refused:\s*/i, "")}</p>}
      {thought.correction && <ActionCorrection correction={thought.correction} />}
    </div>
  </div>;
}
