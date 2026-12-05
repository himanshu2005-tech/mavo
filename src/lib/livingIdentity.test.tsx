import { readFileSync } from 'node:fs';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { LivingIdentity } from '../components/LivingIdentity';
import { livingSignature, ribbonPath } from './livingIdentity';

it('keeps 500 deterministic identities distinct without assigning a unique animation loop', () => {
  const shapes = Array.from({ length: 500 }, (_, i) => [0, 1, 2].map(n => ribbonPath(`crew:${i}`, n)).join('|'));
  expect(new Set(shapes).size).toBe(500);
  expect(livingSignature('crew:a')).toEqual(livingSignature('crew:a'));
  expect(shapes.every(shape => !shape.includes('NaN'))).toBe(true);
});

it('does not fabricate extra members in a single-worker identity', () => {
  const html = renderToStaticMarkup(<LivingIdentity seed="a" name="A" state="ready" />);
  expect(html).toContain('data-members="1"');
  expect(html).not.toContain('class="identity-member"');
  expect(html).not.toContain('<animate');
});

it('respects motion controls and distinguishes active motion from waiting/stopped', () => {
  const css = readFileSync(new URL('../living-identity.css', import.meta.url), 'utf8');
  expect(css).toContain('prefers-reduced-motion');
  expect(css).toContain('[data-motion=off]');
  expect(css).toContain('[data-state=working]');
  expect(css).toContain('[data-state=stopped]');
  expect(css).not.toContain('[data-state=ready] .identity-ribbon');
});
