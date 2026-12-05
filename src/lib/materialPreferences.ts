import { create } from 'zustand';

export type Material = 'glass' | 'solid';
export const MATERIAL_KEY = 'mavo-material-v1';
export function parseMaterial(raw: string | null): Material { return raw === 'solid' ? 'solid' : 'glass'; }
export function effectiveMaterial(value: Material, reducedTransparency: boolean): Material { return reducedTransparency ? 'solid' : value; }
export const useMaterialPreferences = create<{ material: Material; reducedTransparency: boolean; storageError: string | null }>(() => ({ material: 'glass', reducedTransparency: false, storageError: null }));
function apply(material: Material, reducedTransparency: boolean) {
  if (typeof document !== 'undefined') {
    const solid = effectiveMaterial(material, reducedTransparency) === 'solid';
    document.documentElement.dataset.material = solid ? 'solid' : 'glass';
    if (solid) document.documentElement.dataset.lgReduceTransparency = '1';
    else delete document.documentElement.dataset.lgReduceTransparency;
  }
  useMaterialPreferences.setState({ material, reducedTransparency });
}
export function setMaterial(material: Material) {
  const value = parseMaterial(material);
  let storageError: string | null = null;
  try { localStorage.setItem(MATERIAL_KEY, value); } catch { storageError = 'This window was updated, but its material setting could not be saved.'; }
  useMaterialPreferences.setState({ storageError });
  apply(value, useMaterialPreferences.getState().reducedTransparency);
}
let dispose: (() => void) | null = null;
export function startMaterialPreferences() {
  if (dispose) return dispose;
  let saved: string | null = null;
  try { saved = localStorage.getItem(MATERIAL_KEY); } catch { useMaterialPreferences.setState({ storageError: 'Saved material settings could not be read. Glass is used unless Windows requests reduced transparency.' }); }
  const media = window.matchMedia?.('(prefers-reduced-transparency: reduce)');
  apply(parseMaterial(saved), media?.matches ?? false);
  const systemChanged = () => apply(useMaterialPreferences.getState().material, media?.matches ?? false);
  const storageChanged = (e: StorageEvent) => { if (e.key === MATERIAL_KEY || e.key === null) apply(parseMaterial(e.newValue), media?.matches ?? false); };
  media?.addEventListener?.('change', systemChanged);
  window.addEventListener('storage', storageChanged);
  dispose = () => { media?.removeEventListener?.('change', systemChanged); window.removeEventListener('storage', storageChanged); dispose = null; };
  return dispose;
}
