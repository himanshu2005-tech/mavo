import {
  Bell, BookOpen, CalendarDays, CloudSun, Code2, Cpu, Database, FileSearch, FileText, Folder, Globe, Hash, Lightbulb,
  ListTodo, Mail, MessageCircle, Monitor, Newspaper, Search, SquareTerminal, Users, Video, Wrench,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

/** The app an action works in, as its icon: a step reads at a glance as mail, calendar, a page
 *  on the web. Ticks on every line said only that each was done. */
const BY_APP: Record<string, LucideIcon> = {
  gmail: Mail, calendar: CalendarDays, tasks: ListTodo, notion: BookOpen, slack: Hash, whatsapp: MessageCircle,
  browser: Globe, files: Folder, drive: Folder, notes: FileText, terminal: SquareTerminal, project: Code2,
  windows: Monitor, device: Cpu, weather: CloudSun, news: Newspaper, feeds: Newspaper, contacts: Users,
  youtube: Video, data: Database, github: Code2, user: Bell,
};
const BY_ACTION: Record<string, LucideIcon> = {
  think: Lightbulb, find_documents: FileSearch, "browser.search": Search, ask_person: MessageCircle,
};

export function appIcon(op?: string): LucideIcon {
  if (!op) return Wrench;
  return BY_ACTION[op] ?? BY_APP[op.replace(/^google\./, "").split(".")[0]] ?? Wrench;
}

/** Mavo's own bookkeeping, not work the person asked for: never a line of its own. */
export const QUIET_ACTIONS = new Set(["discover_actions"]);
