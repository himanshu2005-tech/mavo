import { Fragment, useRef, useState } from "react";
import { mentionParts, MentionText } from "./CrewMentions";
import { useMotionSettings } from "../lib/motionPreferences";
import type { LetterFormation } from "../lib/letterFormation";

/** Only the visual mirror forms letters. The native textarea owns input, caret,
 * selection, undo and accessibility. Restoring plain text also restores font kerning. */
export function ComposerText({ text, names, formation }: { text: string; names: string[]; formation: LetterFormation | null }) {
  const { enabled, preferences } = useMotionSettings();
  const [finished, setFinished] = useState(-1);
  const active = enabled && preferences.typing && formation?.value === text && formation.id !== finished ? formation : null;
  const latest = useRef<number | null>(null);
  latest.current = active?.id ?? null;
  if (!active) return <MentionText text={text + "\n"} names={names} />;
  let offset = 0;
  return <>{mentionParts(text + "\n", names).map((part, index) => {
    const from = Math.max(0, active.start - offset), to = Math.min(part.text.length, active.end - offset);
    offset += part.text.length;
    const content = to > from ? <>{part.text.slice(0, from)}<span key={active.id} className="letter-formation" onAnimationEnd={event => { if (event.animationName === "mavo-letter-form" && latest.current === active.id) setFinished(active.id); }}>{part.text.slice(from, to)}</span>{part.text.slice(to)}</> : part.text;
    return part.crew ? <span className="mention-tag" key={index}>{content}</span> : <Fragment key={index}>{content}</Fragment>;
  })}</>;
}
