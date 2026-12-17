import { Check, Clock3, X } from "lucide-react";
import { actionName } from "../lib/plainWords";
import { Report } from "./Report";

/** What an agent ran, as it ran: each action tag with its arguments, then what it returned;
 *  last, finish with its answer. Shown as numbered steps: the plain name first, the tag beside
 *  it, its settings as labels, and what came back with how it ended. */
const TAG = /^(?:Approve or decline: )?[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*(?: \{.*\})?$/;

function split(text: string): { calls: string[]; answer: string | null } {
  const lines = text.trim().split(/\r?\n/);
  const end = lines.indexOf("finish");
  return end < 0 ? { calls: lines, answer: null } : { calls: lines.slice(0, end), answer: lines.slice(end + 1).join("\n").trim() };
}

export function isActionLog(text: string): boolean {
  const { calls, answer } = split(text);
  if (!calls.length || (calls.length === 1 && !calls[0])) return answer !== null;
  return TAG.test(calls[0]) && calls.every(l => TAG.test(l) || l.startsWith("→ "));
}

type Step = { tag: string; args: [string, string][]; out: string[] };

/** What it was asked, as the person would say it: the values only, never the field names or
 *  ids. A setting that is on reads as its own words ("empty recycle bin"); one that is off, or
 *  an internal id, is left out. */
/** A mail search as words: "newer_than:2d job" reads "last 2 days · job". */
function searchWords(query: string): string {
  const unit: Record<string, string> = { d: "day", w: "week", m: "month", y: "year", h: "hour" };
  return query.split(/\s+/).filter(Boolean).map(part => {
    const [op, ...rest] = part.split(":"); const v = rest.join(":").replace(/^"|"$/g, "");
    if (!v) return part.replace(/^"|"$/g, "");
    const span = /^(\d+)([dwmyh])$/.exec(v);
    if ((op === "newer_than" || op === "older_than") && span) {
      const n = Number(span[1]), u = unit[span[2]] + (n === 1 ? "" : "s");
      return op === "newer_than" ? `last ${n} ${u}` : `older than ${n} ${u}`;
    }
    const said: Record<string, string> = { from: "from", to: "to", subject: "subject", after: "after", before: "before", label: "in", category: "in", is: "", has: "with", in: "in" };
    return op in said ? `${said[op]} ${v}`.trim() : part;
  }).join(" · ");
}

/** One setting as words. A number says what it counts ("older than 1 day"); a search, what it
 *  looks for; a drive, which drive. */
function settingWords(key: string, value: string): string {
  const days = /^(.*)_days$/.exec(key);
  if (days && /^\d+$/.test(value)) return `${days[1].replace(/_/g, " ")} ${value} day${value === "1" ? "" : "s"}`;
  if (key === "query" || key === "q") return searchWords(value);
  if (key === "drive") return `drive ${value.replace(/:$/, "")}`;
  if (/^(max|limit|count|n)$/.test(key)) return `up to ${value}`;
  if (/^\d+(\.\d+)?$/.test(value)) return `${key.replace(/_/g, " ")} ${value}`;
  return value;
}

function settings(raw: string): [string, string][] {
  if (!raw) return [];
  try {
    const value = JSON.parse(raw) as Record<string, unknown>;
    return Object.entries(value).flatMap(([k, v]): [string, string][] => {
      if (v === null || v === false || v === "" || /(^|_)ids?$/.test(k)) return [];
      if (v === true) return [["", k.replace(/_/g, " ")]];
      const text = Array.isArray(v) ? v.map(x => typeof x === "string" ? x : JSON.stringify(x)).join(", ") : typeof v === "string" ? v : JSON.stringify(v);
      const said = settingWords(k, text);
      return [[k.replace(/_/g, " "), said.length > 70 ? said.slice(0, 70) + "…" : said]];
    });
  } catch { return []; }
}

function ended(out: string[]): "done" | "waiting" | "failed" {
  if (out.some(o => o.startsWith("failed"))) return "failed";
  if (out.some(o => o.startsWith("waiting") || o.startsWith("still waiting"))) return "waiting";
  return "done";
}

export function ActionLog({ text }: { text: string }) {
  const { calls, answer } = split(text);
  const steps: Step[] = [];
  for (const line of calls) {
    if (!line) continue;
    if (line.startsWith("→ ")) { steps[steps.length - 1]?.out.push(line.slice(2)); continue; }
    const bare = line.replace(/^Approve or decline: /, "");
    const space = bare.indexOf(" ");
    steps.push({ tag: space < 0 ? bare : bare.slice(0, space), args: settings(space < 0 ? "" : bare.slice(space + 1)), out: [] });
  }
  return <div className="action-log">
    <ol>{steps.map((s, i) => {
      const state = ended(s.out);
      return <li key={i} data-state={state}>
        <span className="action-log-n" aria-hidden="true">{i + 1}</span>
        <div className="action-log-step">
          {/* Its name in words; the exact action only on hover. */}
          <p className="action-log-head" title={s.tag}><b>{actionName(s.tag)}</b></p>
          {s.args.length > 0 && <p className="action-log-args">{s.args.map(([k, v], j) => <span key={j} title={k || undefined}>{v}</span>)}</p>}
          {s.out.map((o, j) => <p key={j} className="action-log-out" data-alert={o.startsWith("alert") || undefined}>
            {j === 0 && (state === "failed" ? <X size={12} aria-hidden="true" /> : state === "waiting" ? <Clock3 size={12} aria-hidden="true" /> : <Check size={12} aria-hidden="true" />)}
            {o.startsWith("alert:") ? o.slice(6).trim().replace(/^./, c => c.toUpperCase()) : o}</p>)}
        </div>
      </li>;
    })}</ol>
    {answer !== null && <div className="action-log-answer">{answer ? <Report compact text={answer} /> : "Done."}</div>}
  </div>;
}
