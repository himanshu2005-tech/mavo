import "../monogram.css";
import type { BotState } from "./AgentBot";

/** An agent as a person is shown in Contacts: their initials in a quiet grey circle. Its state
 *  is a small dot (working, needs you, stopped), never a glowing shape. */
export function initialsOf(name: string): string {
  const words = name.replace(/[_-]+/g, " ").match(/[A-Za-z0-9]+/g) ?? [];
  if (!words.length) return "·";
  const [first = "", second = ""] = words;
  const letters = second ? first.slice(0, 1) + second.slice(0, 1) : first.slice(0, 2);
  return letters.toUpperCase();
}

export function Monogram({ name, state, label, className }: { name: string; state?: BotState | string; label?: string; className?: string }) {
  return <svg className={"monogram " + (className ?? "")} viewBox="0 0 64 64" data-state={state} role={label ? "img" : undefined}
    aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <title>{name}</title>
    <circle className="monogram-disc" cx="32" cy="32" r="31" />
    <text className="monogram-text" x="32" y="40.5" textAnchor="middle">{initialsOf(name)}</text>
    {state && state !== "idle" && state !== "ready" && <circle className="monogram-dot" cx="53" cy="53" r="8" />}
  </svg>;
}
