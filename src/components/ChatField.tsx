import { useEffect, useRef } from "react";

/** The quiet field behind the chat: a dot grid that drifts slowly, brightens where the pointer
 *  is, and sends a soft wave across while Mavo is thinking. Decoration only: it never takes the
 *  pointer, and is still under reduced motion (the light still follows the pointer). */
export function ChatField({ busy }: { busy: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const field = ref.current;
    const stage = field?.parentElement;
    if (!field || !stage) return;
    let frame = 0, x = 0, y = 0;
    const paint = () => { frame = 0; field.style.setProperty("--mx", `${x}px`); field.style.setProperty("--my", `${y}px`); };
    const move = (event: PointerEvent) => {
      const box = stage.getBoundingClientRect();
      x = event.clientX - box.left; y = event.clientY - box.top;
      field.dataset.lit = "true";
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const leave = () => { field.dataset.lit = "false"; };
    stage.addEventListener("pointermove", move);
    stage.addEventListener("pointerleave", leave);
    return () => { stage.removeEventListener("pointermove", move); stage.removeEventListener("pointerleave", leave); if (frame) cancelAnimationFrame(frame); };
  }, []);
  return <div ref={ref} className="chat-field" data-busy={busy || undefined} aria-hidden="true" />;
}
