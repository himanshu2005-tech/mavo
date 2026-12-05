import { MotionConfig } from "motion/react";
import { useEffect, type ReactNode } from "react";
import { motionEnabled, useMotionPreferences, useMotionSettings } from "../lib/motionPreferences";
import "../motion.css";

/** Delegated visual feedback only. Input updates, IME, selection and submit remain native. */
function TypingFeedback() {
  useEffect(() => {
    let current: HTMLElement | null = null, timer: ReturnType<typeof setTimeout> | undefined;
    const clear = () => { if (timer) clearTimeout(timer); current?.removeAttribute("data-typing"); current = null; };
    const input = (event: Event) => {
      const state = useMotionPreferences.getState();
      if (!motionEnabled(state.preferences, state.systemReduced) || !state.preferences.typing) { clear(); return; }
      const field = event.target;
      if (!(field instanceof HTMLTextAreaElement) && !(field instanceof HTMLInputElement)) return;
      // Never inspect values or animate credentials, files, ranges or toggle controls.
      if (field instanceof HTMLInputElement && !["text", "search", "email", "url", "tel", "number"].includes(field.type)) return;
      const box = field.closest<HTMLElement>(".composer, .ask-box") ?? field;
      if (current !== box) { clear(); current = box; }
      current.setAttribute("data-typing", "true");
      if (timer) clearTimeout(timer);
      timer = setTimeout(clear, 280);
    };
    const unsubscribe = useMotionPreferences.subscribe(() => { const s = useMotionPreferences.getState(); if (!motionEnabled(s.preferences, s.systemReduced) || !s.preferences.typing) clear(); });
    document.addEventListener("input", input, { passive: true });
    document.addEventListener("focusout", clear);
    return () => { clear(); unsubscribe(); document.removeEventListener("input", input); document.removeEventListener("focusout", clear); };
  }, []);
  return null;
}

export function MotionProvider({ children }: { children: ReactNode }) {
  const { enabled, duration } = useMotionSettings();
  return <MotionConfig reducedMotion={enabled ? "user" : "always"} skipAnimations={!enabled} transition={{ type: "tween", duration: enabled ? duration : 0, ease: [.22, .68, 0, 1] }}><TypingFeedback />{children}</MotionConfig>;
}
