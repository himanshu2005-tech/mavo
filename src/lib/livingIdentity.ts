/** Stable procedural identity; no frame loop, timers, random values or model requests. */
export function identityHash(seed: string): number {
  let h = 2166136261;
  for (const char of seed) h = Math.imul(h ^ char.charCodeAt(0), 16777619);
  return (h ^ (h >>> 16)) >>> 0;
}

export function livingSignature(seed: string) {
  const h = identityHash(seed);
  return { key: h.toString(16), hue: 250 + (h % 49), duration: 5.5 + ((h >>> 8) % 60) / 10,
    delay: -((h >>> 15) % 70) / 10, angle: (h >>> 20) % 360,
    direction: h & 1 ? 'normal' : 'reverse' };
}

export function ribbonPath(seed: string, layer: number): string {
  const h = identityHash(seed);
  const phase = ((h >>> (layer * 5)) % 628) / 100;
  const lobes = 3 + ((h >>> 9) % 3);
  const points = Array.from({ length: 65 }, (_, i) => {
    const a = i / 64 * Math.PI * 2;
    const r = 17 + layer * 1.1 + Math.sin(a * lobes + phase) * (2.5 + layer)
      + Math.cos(a * 2 - phase) * 2;
    return `${(32 + Math.cos(a) * r).toFixed(2)},${(32 + Math.sin(a) * r).toFixed(2)}`;
  });
  return `M${points.join(' L')} Z`;
}
