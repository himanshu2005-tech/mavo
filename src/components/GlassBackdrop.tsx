import { useId } from 'react';
import { useSceneEntrance } from './useSceneEntrance';

export const RIBBON_PATH = 'M-170 730C90 820 52 76 285 110S380 606 650 502 898 40 1160 144 1282 702 1620 425';
export const THREAD_PATH = 'M-140 315C138 26 333 210 430 130S767 30 962 338 1267 794 1570 600';

/** Authored vector wallpaper, not agent traffic. Fixed paths never randomize during input. */
export function GlassBackdrop({variant='workspace'}:{variant?:'workspace'|'sheet'}) {
  const id=useId().replace(/[^a-zA-Z0-9_-]/g,'');
  const ref=useSceneEntrance(variant);
  return <svg ref={ref} className="glass-backdrop" data-variant={variant} viewBox="0 0 1440 1000" preserveAspectRatio="none" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id={`ribbon-${id}`} x1="80" y1="80" x2="1370" y2="850" gradientUnits="userSpaceOnUse">
        <stop className="ribbon-dark"/><stop offset=".38" className="ribbon-mid"/><stop offset=".72" className="ribbon-light"/><stop offset="1" className="ribbon-dark"/>
      </linearGradient>
      <radialGradient id={`quiet-${id}`} cx="59%" cy="48%" r="64%">
        <stop offset="0" stopColor="white" stopOpacity=".08"/><stop offset=".42" stopColor="white" stopOpacity=".22"/><stop offset=".83" stopColor="white" stopOpacity="1"/>
      </radialGradient>
      <mask id={`ribbon-mask-${id}`}><rect width="1440" height="1000" fill={`url(#quiet-${id})`}/></mask>
    </defs>
    <g mask={`url(#ribbon-mask-${id})`} fill="none">
      <path className="glass-ribbon" d={RIBBON_PATH} stroke={`url(#ribbon-${id})`} strokeWidth="74"/>
      <path className="glass-ribbon-highlight" d={RIBBON_PATH} transform="translate(0 -36)"/>
      <path className="glass-thread" d={THREAD_PATH}/>
    </g>
  </svg>;
}
