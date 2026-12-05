import { memo, useMemo } from 'react';
import type { BotState } from './AgentBot';
import type { IdentityMember } from '../lib/crewIdentity';
import '../living-identity.css';

interface Props {
  seed: string; name: string; state?: BotState; label?: string; className?: string;
  members?: IdentityMember[];
}

/** Eight plain shapes, one per agent, drawn in ink on a 64-unit square. */
export const SHAPES: Record<string, string> = {
  circle: 'M32 14a18 18 0 1 0 0.01 0Z',
  square: 'M16 16h32v32H16Z',
  triangle: 'M32 13L51 48H13Z',
  diamond: 'M32 11L53 32L32 53L11 32Z',
  hexagon: 'M32 12L49.3 22V42L32 52L14.7 42V22Z',
  half: 'M12 42a20 20 0 0 1 40 0Z',
  plus: 'M26 13h12v13h13v12H38v13H26V38H13V26h13Z',
  ring: 'M32 13a19 19 0 1 0 0.01 0ZM32 23a9 9 0 1 1 -0.01 0Z',
};
const ORDER = Object.keys(SHAPES);

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}

/** Which shape an agent is: fixed by its id, so renaming or changing its team never changes it. */
export function shapeOf(seed: string): string { return ORDER[hash(seed) % ORDER.length]; }

/** A flat shape for an agent, in ink: solid when on, hollow when stopped, a turning dashed ring
 *  only while it is really working, a mark when it needs you or is done. Its helpers are small
 *  squares around it (more than one). Nothing glows; movement means real work. */
export const LivingIdentity = memo(function LivingIdentity({ seed, name, state = 'idle', label, className = '', members = [] }: Props) {
  const shape = useMemo(() => shapeOf(seed), [seed]);
  const visible = members.slice(0, 8);
  return <svg className={`living-identity ${className}`} viewBox="0 0 64 64"
    data-state={state} data-shape={shape} data-members={Math.max(1, visible.length)}
    role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false">
    <title>{name}</title>
    {state === 'working' && <circle className="identity-orbit" cx="32" cy="32" r="29" />}
    <path className="identity-shape" d={SHAPES[shape]} fillRule="evenodd" />
    {visible.length > 1 && visible.map((member, index) => {
      const a = index / visible.length * Math.PI * 2 - Math.PI / 4;
      const x = 32 + Math.cos(a) * 27, y = 32 + Math.sin(a) * 27;
      return <path key={member.key} data-member={member.key} data-state={member.state} className="identity-member"
        d={`M${(x - 2.6).toFixed(1)} ${(y - 2.6).toFixed(1)}h5.2v5.2h-5.2Z`}><title>{member.name}: {member.state}</title></path>;
    })}
    {state === 'needs' && <path className="identity-attention" d="M49 41h12v12H49Z" />}
    {state === 'done' && <path className="identity-complete" d="m46 52 4 4 8-9" />}
  </svg>;
});
