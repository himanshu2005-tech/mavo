import { createContext, type ReactNode } from "react";

/** Kept for pages that still provide it; the header no longer shows a section number. */
export const SectionNumber = createContext<number | null>(null);

/** The top of a page: its title, one quiet line saying what it is for, and its actions. */
export function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode; scene?: string }) {
  return (
    <header aria-label={eyebrow} className="page-bar">
      <div><h1>{title}</h1><p>{description}</p></div>
      {action && <div className="page-bar-tools page-header-actions">{action}</div>}
    </header>
  );
}
