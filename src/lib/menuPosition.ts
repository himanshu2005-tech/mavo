/** Bounded fixed positioning for editable suggestions. Native pickers position themselves. */
export function menuPosition(anchor: {left:number;top:number;bottom:number;width:number}, viewport: {width:number;height:number}) {
  const margin=8, gap=6;
  const below=Math.max(0,viewport.height-anchor.bottom-gap-margin);
  const above=Math.max(0,anchor.top-gap-margin);
  const up=below<160 && above>below;
  const width=Math.min(Math.max(240,anchor.width),Math.max(0,viewport.width-margin*2));
  return {
    left:Math.max(margin,Math.min(anchor.left,viewport.width-width-margin)),width,
    maxHeight:Math.min(312,up?above:below),
    ...(up?{bottom:viewport.height-anchor.top+gap}:{top:anchor.bottom+gap}),
  };
}
