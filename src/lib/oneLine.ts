import { isActionLog } from "../components/ActionLog";
import { actionName } from "./plainWords";

/** A report or update as one plain line for a list: its first thing in words. A report written
 *  in LaTeX loses its commands ("\section{Plan}" reads "Plan"); an agent's action log reads as
 *  its first step and what came back ("Delete old temp files · deleted 27 files"), or its answer.
 *  Lists showed "\section{…}" and "windows.clean_temp {…}" as they were. */
export function oneLine(text?: string | null): string {
  const raw = (text ?? "").trim();
  if (!raw) return "";
  if (isActionLog(raw)) {
    const lines = raw.split(/\r?\n/);
    const end = lines.indexOf("finish");
    const answer = end >= 0 ? lines.slice(end + 1).join("\n").trim() : "";
    if (answer) return oneLine(answer);
    const tag = lines[0].replace(/^Approve or decline: /, "").split(" ")[0];
    const out = lines.find(l => l.startsWith("→ "))?.slice(2) ?? "";
    return [actionName(tag), out].filter(Boolean).join(" · ");
  }
  // A log already squeezed into one line by the server ("windows.clean_temp {…} → deleted 27 files").
  const flat = /^(?:Approve or decline: )?([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)(?:\s+\{.*?\})?(?:\s*→\s*(.*?))?(?:\s+[a-z][a-z0-9_]*\.[a-z0-9_]+\s|$)/s.exec(raw);
  if (flat) return [actionName(flat[1]), (flat[2] ?? "").trim()].filter(Boolean).join(" · ");
  const first = raw.split(/\r?\n/).map(l => markWords(latexWords(l)).trim()).find(Boolean) ?? "";
  return first;
}

/** Markdown marks left out of a one-line list: "## Plan" reads "Plan", "**3 open**" reads "3 open". */
export function markWords(text: string): string {
  return text
    .replace(/^\s{0,3}(?:#{1,6}\s+|[-*+]\s+|>\s?)/, "")
    .replace(/\[([^\]]+)\]\([^)\s]+\)/g, "$1")
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^\|\s*|\s*\|$/g, "")
    .replace(/\s*\|\s*/g, " · ");
}

/** LaTeX commands said as their words: \textbf{x} as x, \href{url}{words} as words. */
export function latexWords(text: string): string {
  return text
    .replace(/\\\\(?:\[[^\]\n]*\])?/g, " ")
    .replace(/\\-/g, "-")
    .replace(/\\href\{[^}]*\}\{([^}]*)\}/g, "$1")
    .replace(/\\(?:textbf|textit|emph|underline|section\*?|subsection\*?|item)\s*\{([^}]*)\}/g, "$1")
    .replace(/\\(?:begin|end)\{[^}]*\}/g, "")
    .replace(/\\item\b/g, "•")
    .replace(/\\([$%&#_])/g, "$1")
    .replace(/\\[a-zA-Z]+\*?/g, "")
    .replace(/[{}]/g, "")
    .replace(/\s{2,}/g, " ");
}

/** An agent's name as the person knows it: a one-time task's helper is "One-time task", never
 *  "One-time access f45edb71-887b-…". */
export function agentWords(name?: string | null): string {
  if (!name) return "You";
  return /^one-time access\b/i.test(name) ? "One-time task" : name;
}
