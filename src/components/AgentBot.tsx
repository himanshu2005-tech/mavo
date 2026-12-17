import type { CSSProperties } from "react";
import { initialsOf } from "./Monogram";

export type BotState = "idle" | "ready" | "working" | "needs" | "stopped" | "done";
function hash(seed: string): number {
  let value = 2166136261;
  for (const ch of seed) value = Math.imul(value ^ ch.charCodeAt(0), 16777619);
  value = Math.imul(value ^ (value >>> 15), 0x2c1b3c6d);
  return (value ^ (value >>> 13)) >>> 0;
}
const PALETTE = ["blue", "violet", "teal", "orange", "amber", "rose"];
export function paletteStyle(seed: string): CSSProperties {
  const h = Math.imul(hash(seed) ^ 0x9e3779b9, 0x85ebca6b) >>> 0;
  return { ["--identity" as string]: `var(--c-${PALETTE[(h >>> 16) % PALETTE.length]})` };
}
// Pure legacy helpers retained for preview/import compatibility, not the avatar renderer.
export function botParts(seed: string) {
  const h = hash(seed || "?");
  return { head: h % 4, antenna: (h >>> 3) % 4, eyes: (h >>> 6) % 5, mouth: (h >>> 9) % 4, blink: (h >>> 12) % 7 };
}
export function orbHues(seed: string) {
  const h = hash(seed || "?");
  return { base: h % 360, near: 40 + ((h >>> 9) % 60), far: 80 + ((h >>> 15) % 90), turn: 10 + ((h >>> 21) % 8), delay: (h >>> 4) % 9 };
}
export function AgentBot({ seed, state = "idle", label, className }: { seed: string; state?: BotState; label?: string; className?: string }) {
  // Initials, not a glyph: a member's seed ends in its key ("member:<crew>:planner").
  const name = seed.startsWith("member:") ? seed.split(":").pop() ?? seed : seed;
  return <svg className={"agent-bot crew-initials " + (className ?? "")} viewBox="0 0 32 32" data-state={state} role={label ? "img" : undefined}
    aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <title>{name}</title>
    <text x="16" y="20.6" textAnchor="middle">{initialsOf(name)}</text>
  </svg>;
}
