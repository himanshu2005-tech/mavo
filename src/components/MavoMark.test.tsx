import { renderToStaticMarkup } from 'react-dom/server';
import { readFileSync } from 'node:fs';
import { expect, it, vi } from 'vitest';
import { MavoMark, MavoSymbol, SYMBOL_CORE, SYMBOL_M } from './MavoMark';
import { Brand } from './Brand';
import { applyAccent } from '../lib/theme';

it('is the Mavo symbol standing for the "M", then "avo" in the text colour',()=>{
  const ui=renderToStaticMarkup(<MavoMark/>);
  expect(ui).toContain(`d="${SYMBOL_M}"`);expect(ui).toContain(`d="${SYMBOL_CORE}"`);
  expect(ui).toContain('class="mavo-symbol-core"');expect(ui).toContain('>avo</tspan>');
  expect(ui).not.toContain('<rect');  // no tile, no border
  const css=readFileSync(new URL('../finish.css',import.meta.url),'utf8');
  expect(css).toContain('.mavo-symbol-m { fill: var(--mark-ink, var(--text)); }');
  expect(css).toContain('.mavo-symbol-core { fill: #a69dc4; }');expect(css).toContain('[data-theme=light] .mavo-symbol-core { fill: #6a5d99; }');
});
it('draws the symbol alone at any size',()=>{
  const ui=renderToStaticMarkup(<MavoSymbol size={40} label="Mavo"/>);
  expect(ui).toContain('viewBox="0 0 32 32"');expect(ui).toContain('width="40"');expect(ui).toContain('aria-label="Mavo"');
});
it('keeps brand decoration out of screen reader navigation, unless explicitly named',()=>{
  expect(renderToStaticMarkup(<MavoMark/>)).toContain('aria-hidden="true"');
  expect(renderToStaticMarkup(<MavoMark label="Mavo icon"/>)).toContain('aria-label="Mavo icon"');
  expect(renderToStaticMarkup(<Brand/>)).toContain('aria-label="Mavo"');
});
it('ships valid regenerated Windows icon entries and a small high-DPI PNG',()=>{
  const ico=readFileSync(new URL('../../src-tauri/icons/icon.ico',import.meta.url));
  expect(ico.readUInt16LE(0)).toBe(0);expect(ico.readUInt16LE(2)).toBe(1);
  const count=ico.readUInt16LE(4);expect(count).toBeGreaterThan(1);
  const sizes=[];
  for(let i=0;i<count;i++){
    const pos=6+i*16, width=ico[pos]||256, height=ico[pos+1]||256;
    expect(width).toBe(height);sizes.push(width);
    expect(ico.readUInt32LE(pos+12)+ico.readUInt32LE(pos+8)).toBeLessThanOrEqual(ico.length);
  }
  expect(sizes).toContain(32);expect(sizes).toContain(256);
  const png=readFileSync(new URL('../../src-tauri/icons/32x32.png',import.meta.url));
  expect(png.subarray(1,4).toString()).toBe('PNG');expect(png.readUInt32BE(16)).toBe(32);expect(png.readUInt32BE(20)).toBe(32);
});
it('reuses the existing purple rather than retaining the blue-grey surface palette',()=>{
  const css=readFileSync(new URL('../glass.css',import.meta.url),'utf8');
  expect(css).toContain('--accent: var(--c-violet)');
  for(const old of ['#bac8e5','#445b81','#0b0d10','#171a1f','97 121 160'])expect(css).not.toContain(old);
  expect(css).toContain('--accent-solid: #f4f4f5'); // primary buttons stay monochrome.
});
it('applies violet without resetting the saved light/dark preference',()=>{
  const dataset={theme:'dark',accent:'lime'};vi.stubGlobal('document',{documentElement:{dataset}});
  try{applyAccent();expect(dataset).toEqual({theme:'dark',accent:'violet'});}finally{vi.unstubAllGlobals();}
});
it('gives the top bar a denser backing without fading its navigation controls',()=>{
  const css=readFileSync(new URL('../glass.css',import.meta.url),'utf8');
  const header=css.match(/\.refined-workspace \.home-bar \{([^}]+)\}/)?.[1];
  expect(header).toContain('color-mix(in srgb, var(--glass-chrome) 48%, var(--surface))');
  expect(header).not.toMatch(/(?:^|;)\s*opacity\s*:/);
});
