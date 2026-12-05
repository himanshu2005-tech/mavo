import { Layers } from 'lucide-react';
import { setMaterial, useMaterialPreferences, type Material } from '../lib/materialPreferences';

export function MaterialSettings() {
  const { material, reducedTransparency, storageError } = useMaterialPreferences();
  return <section className="list-card material-settings" aria-label="Material settings">
    <div className="list-row"><Layers size={19} aria-hidden="true"/><div className="min-w-0 flex-1"><h2>Surface material</h2><p>Soft glass, or a quieter solid finish.</p></div>
      <div className="segmented" role="group" aria-label="Surface material">{(['glass','solid'] as Material[]).map(value=><button type="button" key={value} aria-pressed={material===value} disabled={reducedTransparency} onClick={()=>setMaterial(value)}>{value==='glass'?'Glass':'Solid'}</button>)}</div>
    </div>
    {(reducedTransparency || storageError) && <p className="material-note" role="status">{reducedTransparency?'Windows requests reduced transparency. Solid surfaces are active.':storageError}</p>}
  </section>;
}
