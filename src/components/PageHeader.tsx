import { motion } from "motion/react";
import { createContext, useContext, type ReactNode } from "react";

/** The number of the section a page belongs to (Settings is 03…), shown large and faint beside
 *  its title, as setup shows its steps. Given by the sheet that lists the sections. */
export const SectionNumber = createContext<number | null>(null);

const rise = { hidden: { opacity: 0, y: 12 }, shown: { opacity: 1, y: 0, transition: { duration: .5, ease: [.16, 1, .3, 1] } } } as const;

/** The top of a page: a small grey label, a large title, one quiet line, and the section's
 *  number low and faint on the right. Each part rises in, one after another. */
export function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode; scene?: string }) {
  const number = useContext(SectionNumber);
  return (
    <header aria-label={eyebrow} className="hero hero-assistant">
      <motion.div className="hero-copy" initial="hidden" animate="shown" variants={{ shown: { transition: { staggerChildren: .07 } } }}>
        <motion.p className="hero-eyebrow" variants={rise}>{eyebrow}</motion.p>
        <motion.h1 variants={rise}>{title}</motion.h1>
        <motion.p className="hero-line" variants={rise}>{description}</motion.p>
        {action && <motion.div className="page-header-actions hero-actions" variants={rise}>{action}</motion.div>}
      </motion.div>
      {number !== null && <motion.span className="hero-numeral" aria-hidden="true" initial={{ opacity: 0, x: 32 }} animate={{ opacity: 1, x: 0 }}
        transition={{ duration: .9, ease: [.16, 1, .3, 1] }}>{String(number).padStart(2, "0")}</motion.span>}
    </header>
  );
}
