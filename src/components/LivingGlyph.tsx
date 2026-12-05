import type { CSSProperties } from "react";
import type { BotState } from "./AgentBot";
import "../glyphs.css";

function hash(seed: string): number {
  let n = 2166136261;
  for (const char of seed) n = Math.imul(n ^ char.charCodeAt(0), 16777619);
  n = Math.imul(n ^ n >>> 16, 0x21f0aaad);
  return (n ^ n >>> 15) >>> 0;
}
const round = (n: number) => Math.round(n * 100) / 100;
/** Rounded, asymmetric folded branches — not a circle or random-per-render blob. */
export function glyphShape(seed: string) {
  const h = hash(seed), arms = 3 + h % 3, phase = ((h >>> 8) % 36000) * Math.PI / 18000;
  const points = Array.from({ length: arms * 2 }, (_, i) => {
    const angle = phase + i * Math.PI / arms;
    const radius = i % 2 ? 5 + ((h >>> (i % 16)) % 3) : 15 + ((h >>> (i % 19)) % 3);
    return [20 + Math.cos(angle) * radius, 20 + Math.sin(angle) * radius];
  });
  const mid = (a: number[], b: number[]) => `${round((a[0]+b[0])/2)},${round((a[1]+b[1])/2)}`;
  const outline = `M${mid(points.at(-1)!, points[0])} ` + points.map((p, i) => `Q${round(p[0])},${round(p[1])} ${mid(p, points[(i+1)%points.length])}`).join(" ") + " Z";
  const spine = points.filter((_, i) => i % 2 === 0).map(p => `M20,20 L${round(20+(p[0]-20)*.62)},${round(20+(p[1]-20)*.62)}`).join(" ");
  return { outline, spine, arms, hue: (h % 3600) / 10, delay: -(h % 63) / 10, duration: 5.5 + (h % 24) / 10 };
}
/** Shared geometry for standalone agents and their exact piece in a Crew assembly. */
export function GlyphMark({ seed, state }: { seed: string; state: BotState }) {
  const shape = glyphShape(seed), core = seed === "mavo";
  return <g className={"glyph-unit" + (core ? " glyph-core" : "")} data-seed={seed} data-state={state} style={{ "--glyph-hue": shape.hue, "--glyph-delay": `${shape.delay}s`, "--glyph-period": `${shape.duration}s` } as CSSProperties}>
    <g className="glyph-body"><path className="glyph-shell" d={shape.outline} /><path className="glyph-veins" d={shape.spine} />
      <path className="glyph-heart" d={core ? "M15 23V16l5 5 5-5v7" : "M20 16.8 23.2 20 20 23.2 16.8 20Z"} />
      {state === "needs" && <path className="glyph-attention" d="M20 12V17M20 24V25" />}
    </g>
  </g>;
}
export function LivingGlyph({ seed, state, label, className }: { seed: string; state: BotState; label?: string; className?: string }) {
  return <svg className={"agent-bot agent-glyph " + (className ?? "")} viewBox="0 0 40 40" data-state={state} data-identity-seed={seed} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false"><GlyphMark seed={seed} state={state}/></svg>;
}
