import { expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import { MaterialSettings } from '../components/MaterialSettings';
import { parseMaterial, effectiveMaterial, setMaterial, useMaterialPreferences, startMaterialPreferences, MATERIAL_KEY } from './materialPreferences';

it.each([null,'','wrong','{}','null','GLASS','x'.repeat(2048)])('normalizes missing or invalid stored material: %s',value=>{ expect(parseMaterial(value)).toBe('glass'); });
it('respects a solid preference and OS reduction independently',()=>{
  expect(parseMaterial('solid')).toBe('solid');
  expect(effectiveMaterial('glass',false)).toBe('glass');
  expect(effectiveMaterial('glass',true)).toBe('solid');
  expect(effectiveMaterial('solid',false)).toBe('solid');
});
it('reports storage failure without preventing an immediate change',()=>{
  vi.stubGlobal('localStorage',{setItem(){throw Error('Unavailable');}});
  try {setMaterial('solid');expect(useMaterialPreferences.getState().material).toBe('solid');expect(useMaterialPreferences.getState().storageError).toContain('could not be saved');}
  finally{vi.unstubAllGlobals();useMaterialPreferences.setState({material:'glass',reducedTransparency:false,storageError:null});}
});
it('exposes accessible controls without changing runtime or provider policy',()=>{
  const html=renderToStaticMarkup(createElement(MaterialSettings));
  expect(html).toContain('aria-label="Surface material"');
  expect(html).toContain('aria-pressed="true">Glass');expect(html).toContain('Solid');
  expect(html).not.toMatch(/API key|approval|permission/);
});
it('restores, synchronizes and cleans up system/cross-window listeners',()=>{
  const events=new Map<string,(e: {key:string|null;newValue:string|null})=>void>();
  let mediaChange:(()=>void)|undefined;
  const media={matches:false,addEventListener:vi.fn((_type,cb)=>{mediaChange=cb;}),removeEventListener:vi.fn()};
  const dataset:Record<string,string>={};const values=new Map([[MATERIAL_KEY,'solid']]);
  vi.stubGlobal('document',{documentElement:{dataset}});
  vi.stubGlobal('localStorage',{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)});
  vi.stubGlobal('window',{matchMedia:()=>media,addEventListener:(key:string,cb:(e:{key:string|null;newValue:string|null})=>void)=>events.set(key,cb),removeEventListener:(key:string)=>events.delete(key)});
  let dispose:(()=>void)|undefined;
  try {
    dispose=startMaterialPreferences();expect(startMaterialPreferences()).toBe(dispose);
    expect(dataset.material).toBe('solid');expect(dataset.lgReduceTransparency).toBe('1');
    setMaterial('glass');expect(dataset.material).toBe('glass');expect(dataset.lgReduceTransparency).toBeUndefined();
    media.matches=true;mediaChange!();expect(dataset.material).toBe('solid');
    expect(useMaterialPreferences.getState().material).toBe('glass'); // OS override is not persisted.
    events.get('storage')!({key:MATERIAL_KEY,newValue:'solid'});expect(useMaterialPreferences.getState().material).toBe('solid');
    media.matches=false;mediaChange!();expect(dataset.material).toBe('solid');
    events.get('storage')!({key:null,newValue:null});expect(dataset.material).toBe('glass');
  } finally {dispose?.();expect(events.size).toBe(0);vi.unstubAllGlobals();useMaterialPreferences.setState({material:'glass',reducedTransparency:false,storageError:null});}
});
