import { Bot, Compass, ShieldCheck } from "lucide-react";
import { plainText } from "../lib/plainWords";
import type { FlowStage } from "./AgentFlow";

type Who = "planner" | "checker" | "other";
const kindOf = (who: string): Who => /checker/i.test(who) ? "checker" : /planner|decid/i.test(who) ? "planner" : "other";
const ICONS = { planner: Compass, checker: ShieldCheck, other: Bot };

/** What the planner and checker are saying in a run, as a short chat: who said what, the
 *  checker's verdict as a tag, and a typing bubble for whoever is thinking right now. Folded
 *  away until opened; shown only for runs that think in two voices. */
export function ThinkingTalk({ stages, running }: { stages?: FlowStage[] | null; running: boolean }) {
  const think = (stages ?? []).filter(s => s.stage === "think");
  const talk = think.flatMap(s => s.conversation ?? []).filter(t => t.said?.trim());
  const lastLine = think.flatMap(s => s.lines ?? []).at(-1) ?? "";
  // "Planner is deciding", "Checker is reviewing it", "Planner is fixing it": someone is mid-turn.
  const busy = running && /is (deciding|reviewing|fixing)/i.test(lastLine)
    ? (/checker/i.test(lastLine) ? "Checker" : lastLine.split(" is ")[0] || "Planner") : null;
  if (!talk.length && !busy) return null;
  return <details className="thinking-talk">
    <summary>Thinking{busy ? <span className="thinking-live"> · {busy} {/review/i.test(lastLine) ? "is checking" : "is thinking"}</span> : null}</summary>
    <ol className="thinking-list">
      {talk.map((t, i) => {
        const kind = kindOf(t.who);
        const Icon = ICONS[kind];
        const said = plainText(t.said.replace(/^Already:\s*/, "Already done: "));
        const passed = kind === "checker" && /^(pass|ok|looks right|approved?)\.?$/i.test(t.said.trim());
        return <li key={i} data-who={kind}>
          <span className="thinking-avatar" aria-hidden="true"><Icon size={14} /></span>
          <div className="thinking-bubble">
            <b>{t.who}{passed && <span className="thinking-tag" data-tone="good">Looks right</span>}</b>
            {!passed && <p>{said}</p>}
          </div>
        </li>;
      })}
      {busy && <li data-who={kindOf(busy)} className="thinking-typing">
        <span className="thinking-avatar" aria-hidden="true">{(() => { const Icon = ICONS[kindOf(busy)]; return <Icon size={14} />; })()}</span>
        <div className="thinking-bubble"><b>{busy}</b><span className="thinking-dots" role="status" aria-label={`${busy} is thinking`}><i /><i /><i /></span></div>
      </li>}
    </ol>
  </details>;
}
