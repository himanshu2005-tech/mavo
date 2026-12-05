import { BookOpen, Boxes, Brain, CalendarClock, History, Menu, Settings, X, Zap, type LucideIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type MenuPage = "resources" | "library" | "knowledge" | "actions" | "timeline" | "activity" | "settings";

const ITEMS: { id: MenuPage; label: string; icon: LucideIcon }[] = [
  { id: "resources", label: "Connections", icon: Boxes },
  { id: "library", label: "Library", icon: BookOpen },
  { id: "knowledge", label: "Knowledge", icon: Brain },
  { id: "actions", label: "Action rules", icon: Zap },
  { id: "timeline", label: "What's next", icon: CalendarClock },
  { id: "activity", label: "What happened", icon: History },
  { id: "settings", label: "Settings", icon: Settings },
];

const ease = [.16, 1, .3, 1] as const;

/** Everything that is not the chat or the map, behind one button: a panel slides in from the
 *  right, its items rising in one after another. Esc, the backdrop or a choice closes it. */
export function NavMenu({ onOpen }: { onOpen: (page: MenuPage) => void }) {
  const [open, setOpen] = useState(false);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", close);
    const focus = window.setTimeout(() => first.current?.focus(), 120);
    return () => { window.removeEventListener("keydown", close); window.clearTimeout(focus); };
  }, [open]);
  const pick = (page: MenuPage) => { setOpen(false); onOpen(page); };
  return <>
    <button type="button" className="bar-button nav-menu-button" aria-label="Menu" title="Menu" aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(true)}>
      <Menu size={18} strokeWidth={1.8} />
    </button>
    {typeof document !== "undefined" && createPortal(<AnimatePresence>
      {open && <motion.div key="nav-menu" className="nav-menu-layer" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .25 }}>
        <div className="nav-menu-backdrop" onClick={() => setOpen(false)} />
        <motion.aside className="nav-menu" role="dialog" aria-modal="true" aria-label="Menu"
          initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ duration: .45, ease }}>
          <header className="nav-menu-head">
            <span>Menu</span>
            <button type="button" className="nav-menu-close" aria-label="Close menu" onClick={() => setOpen(false)}><X size={17} /></button>
          </header>
          <motion.ul initial="hidden" animate="shown" variants={{ shown: { transition: { staggerChildren: .045, delayChildren: .12 } } }}>
            {ITEMS.map(({ id, label, icon: Icon }, i) => <motion.li key={id} variants={{ hidden: { opacity: 0, x: 24 }, shown: { opacity: 1, x: 0, transition: { duration: .4, ease } } }}>
              <button type="button" ref={i === 0 ? first : undefined} onClick={() => pick(id)}>
                <span className="nav-menu-icon"><Icon size={17} strokeWidth={1.7} /></span>{label}
              </button>
            </motion.li>)}
          </motion.ul>
        </motion.aside>
      </motion.div>}
    </AnimatePresence>, document.body)}
  </>;
}
