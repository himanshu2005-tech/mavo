import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { GlassBackdrop, RIBBON_PATH, THREAD_PATH } from './GlassBackdrop';

it('draws authored ribbon geometry, not assumed agent activity or randomized work',()=>{
  const html=renderToStaticMarkup(<GlassBackdrop/>);
  expect(html).toContain(RIBBON_PATH);expect(html).toContain(THREAD_PATH);
  expect(html).toContain('aria-hidden="true"');expect(html).toContain('focusable="false"');
  expect(html).not.toMatch(/<animate|<filter|<image|<script|<text|<button|data-agent|onClick/);
  expect(html).toContain('viewBox="0 0 1440 1000"');
});
it('keeps gradients and masks isolated when a workspace sheet is open',()=>{
  const html=renderToStaticMarkup(<><GlassBackdrop/><GlassBackdrop variant="sheet"/></>);
  const ids=[...html.matchAll(/ id="([^"]+)"/g)].map(match=>match[1]);
  expect(ids).toHaveLength(6);expect(new Set(ids).size).toBe(6);
  for(const id of ids)expect(html).toContain(`url(#${id})`);
  expect(html).toContain('data-variant="sheet"');
});
it('keeps the same composition across rerenders and sizes',()=>{
  expect(renderToStaticMarkup(<GlassBackdrop/>)).toBe(renderToStaticMarkup(<GlassBackdrop/>));
  expect(RIBBON_PATH).not.toMatch(/NaN|Infinity/);
  expect(THREAD_PATH).not.toMatch(/NaN|Infinity/);
});
