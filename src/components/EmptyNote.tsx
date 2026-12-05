import { Info } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useId, useRef, useState } from "react";

/** An empty place, said lightly and centred: a short headline ("Zip. Nada."), one plain line,
 *  and an "i" that explains what this place is for, so an empty screen still teaches. */
export function EmptyNote({ word, line, info, className }: { word: string; line?: string; info?: string; className?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId(), box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return <div className={"empty-note" + (className ? ` ${className}` : "")} ref={box}>
    <p className="empty-note-word">{word}</p>
    {line && <p className="empty-note-line">{line}</p>}
    {info && <>
      <button type="button" className="empty-note-info" aria-label="What is this?" aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}><Info size={14} /></button>
      <AnimatePresence>{open && <motion.p id={id} role="note" className="empty-note-help"
        initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: .2 }}>{info}</motion.p>}</AnimatePresence>
    </>}
  </div>;
}
