import { useEffect, useState, type ReactNode } from "react";
import { useMotionSettings } from "../lib/motionPreferences";
import "../reply-ink.css";

/** Shared loading ink for real streams and the brief reveal of a newly completed reply. */
export function ReplyInk({ children, loading, accessibleText }: { children: ReactNode; loading: boolean; accessibleText?: string }) {
  return <span className="reply-ink" data-loading={loading} aria-busy={loading}>
    <span className="reply-words" aria-hidden={loading && !!accessibleText ? true : undefined}>{children}</span>
    {loading && <span className="type-caret" aria-hidden="true" />}
    {loading && accessibleText && <span className="sr-only">{accessibleText}</span>}
  </span>;
}

/** Text that types itself out once, quickly (about a second, however long), for a reply that just
 *  arrived. Replies already there when a chat opens show at once. Still for reduced motion. */
export function TypedText({ text, animate }: { text: string; animate: boolean }) {
  const { enabled, preferences } = useMotionSettings();
  const reveal = animate && enabled && preferences.replies;
  const [shown, setShown] = useState(reveal ? 0 : text.length);
  useEffect(() => {
    if (!reveal || document.hidden) { setShown(text.length); return; }
    let frame = 0;
    const started = performance.now();
    const total = Math.min(1100, 250 + text.length * 6);  // short replies quickly, long ones capped
    const step = (now: number) => {
      const done = Math.min(1, (now - started) / total);
      const eased = 1 - Math.pow(1 - done, 2);
      setShown(Math.round(text.length * eased));
      if (done < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [text, reveal]);
  const visible = reveal ? shown : text.length;
  const typing = visible < text.length;
  return <ReplyInk loading={typing} accessibleText={typing ? text : undefined}>{text.slice(0, visible)}</ReplyInk>;
}
