export interface InsertedLetters { start: number; end: number }
export interface LetterFormation extends InsertedLetters { id: number; value: string }

/** A presentation-only range, in native textarea UTF-16 offsets. No input mutation. */
export function insertedLetters(previous: string, next: string, inputType: string, composing: boolean, caretEnd?: number | null): InsertedLetters | null {
  if (composing || inputType !== "insertText" || previous === next || typeof Intl.Segmenter !== "function") return null;
  let start = 0;
  while (start < previous.length && start < next.length && previous[start] === next[start]) start++;
  let tail = 0;
  while (tail < previous.length - start && tail < next.length - start && previous[previous.length - tail - 1] === next[next.length - tail - 1]) tail++;
  let end = next.length - tail;
  if (end <= start || end - start > 24) return null; // deletions and bulk input stay immediate
  const inserted = next.slice(start, end);
  // Identical characters can make the diff ambiguous: follow the native caret, not the tail.
  if (caretEnd != null && Number.isInteger(caretEnd) && caretEnd >= inserted.length && caretEnd <= next.length && next.slice(caretEnd - inserted.length, caretEnd) === inserted) {
    start = caretEnd - inserted.length; end = caretEnd;
  }
  // Keep contextual/bidi shaping entirely native rather than introducing run boundaries.
  if (/[\p{Script=Arabic}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Devanagari}\p{Script=Telugu}\p{Script=Tamil}\p{Script=Malayalam}\p{Script=Bengali}]/u.test(next)) return null;
  const graphemes = new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(next);
  const first = graphemes.containing(start), last = graphemes.containing(end - 1);
  return first && last ? { start: first.index, end: last.index + last.segment.length } : null;
}
