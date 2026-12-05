/** Whether a model looks like a lighter one, from its name only (never by calling it, which
 *  would spend tokens): a size under 14B in the name (qwen2.5:3b, llama-3.1-8b), or a light
 *  tier's name (mini, nano, Haiku, Flash, lite…). Only a hint for Mavo Core: any model is
 *  allowed. */
const TIERS = /(?<![a-z])(mini|nano|tiny|small|lite|haiku|flash|instant|micro)(?![a-z])/i;

export function looksLight(model: string): boolean {
  const name = model.toLowerCase();
  const moe = name.match(/(\d+)x(\d+(?:\.\d+)?)b/);
  const sizes = moe ? [Number(moe[1]) * Number(moe[2])] : [...name.matchAll(/(?<![\d.])(\d+(?:\.\d+)?)\s*b(?![a-z])/g)].map(m => Number(m[1]));
  if (sizes.length) return Math.max(...sizes) < 14;
  return TIERS.test(name);
}
