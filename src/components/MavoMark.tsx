/** The Mavo symbol: a solid, square-cut "M" with one small block above it, the Core its agents
 *  report to. The M takes the text colour; the Core block is Mavo's violet. */
export const SYMBOL_M = "M4 28V9h6.5L16 17.5 21.5 9H28v19h-5.5V18.5L16 27l-6.5-8.5V28z";
export const SYMBOL_CORE = "M13 3h6v5h-6z";

/** The symbol alone, on a 32-unit square. */
export function MavoSymbol({ size = 22, className, label }: { size?: number; className?: string; label?: string }) {
  return <svg className={`mavo-symbol${className ? ` ${className}` : ""}`} width={size} height={size} viewBox="0 0 32 32"
    data-brand-mark="symbol" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <path className="mavo-symbol-m" d={SYMBOL_M} /><path className="mavo-symbol-core" d={SYMBOL_CORE} />
  </svg>;
}

/** Mavo's wordmark: the symbol stands for the "M", then "avo" in the theme's text colour. No tile,
 *  no border. `size` is its height. Decorative unless named. */
export function MavoMark({ size = 22, className, label }: { size?: number; className?: string; label?: string }) {
  return <svg className={`mavo-word${className ? ` ${className}` : ""}`} width={Math.round(size * 2.55)} height={size} viewBox="0 0 66 26"
    data-brand-mark="wordmark" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <g transform="translate(-1.5 0) scale(.82)"><path className="mavo-symbol-m" d={SYMBOL_M} /><path className="mavo-symbol-core" d={SYMBOL_CORE} /></g>
    <text x="23.5" y="22.5"><tspan className="mavo-avo">avo</tspan></text>
  </svg>;
}
