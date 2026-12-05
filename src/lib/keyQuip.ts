/** A little personality where people trip over an API key: typed by hand, pasted with stray
 *  spaces, or only half copied. Returns the key as kept and what to say, if anything. */
export interface KeyState { typed: number; pasted: boolean }

export function keyQuip(value: string, how: string, state: KeyState): { clean: string; quip: string | null; state: KeyState } {
  const clean = value.replace(/\s+/g, "");
  let { typed, pasted } = state;
  if (how.startsWith("insertFromPaste")) pasted = true;
  if (how.startsWith("insertText")) typed += 1;
  if (!clean) { typed = 0; pasted = false; }
  const quip = clean !== value && clean ? "Trimmed the stray spaces. Keys are picky."
    : !pasted && typed >= 6 ? "Who in the world types an API key? Paste it."
    : pasted && clean.length > 0 && clean.length < 20 ? "That's a short key. Most are longer. Copied all of it?"
    : null;
  return { clean, quip, state: { typed, pasted } };
}
