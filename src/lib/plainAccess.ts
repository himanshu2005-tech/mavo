/** Access an agent has, in everyday words anyone can read: never "feeds:bbc-tech:read".
 *  The codes stay inside the app; people see "Read news from BBC Tech". */

const GOOGLE: Record<string, string> = {
  "gmail:read": "See who emailed you and the subject",
  "gmail:body": "Read your emails",
  "gmail:send": "Send emails for you",
  "gmail:modify": "Tidy your inbox (drafts, archive, mark as read)",
  "calendar:read": "See your calendar",
  "calendar:write": "Add and change calendar events",
  "tasks:read": "See your to-do list",
  "tasks:write": "Add and tick off to-dos",
  "drive:read": "See your Google Drive file names",
  "contacts:read": "See your contacts",
  "youtube:read": "See new videos from channels you follow",
};

const GITHUB: Record<string, string> = {
  "repo:read": "See your GitHub projects",
  "issues:read": "Read GitHub issues",
  "pulls:read": "Read GitHub pull requests",
  "workflows:read": "See if your GitHub builds pass",
  "issues:write": "Write GitHub issues and comments",
};

const OTHER: Record<string, string> = {
  "notifications:show": "Send you alerts",
  "weather:read": "Check the weather",
  "device:read": "Check how this computer is doing",
  "device:clean_temp": "Clear junk files on this computer",
  "model:invoke": "Think with AI",
  "user.remind": "Remind you",
};

const ACTIONS: Record<string, string> = {
  "browser.open": "Open web pages",
  "browser.read": "Read web pages",
  "browser.fetch": "Read web pages and PDFs",
  "browser.click": "Click on web pages",
  "browser.type": "Type on web pages",
  "terminal.run": "Run commands on this computer",
  "files.read": "Read your files",
  "files.write": "Save files",
  "notifications.show": "Send you alerts",
  "gmail.send": "Send emails for you",
  "gmail.draft": "Write email drafts",
  "calendar.create": "Add calendar events",
  "tasks.create": "Add to-dos",
};

export const MAVO_NEWS = "Read Mavo News";

/** Access codes for a list the person reads: all news sources as one "Mavo News" entry, each
 *  other code once, in order. */
export function groupedAccess(codes: string[]): string[] {
  const seen = new Set<string>();
  return codes.map(c => c.startsWith("feeds:") ? "feeds:mavo-news:read" : c).filter(c => !seen.has(c) && seen.add(c) !== undefined);
}

function words(text: string): string {
  return text.replace(/[._:-]+/g, " ").trim().replace(/^\w/, c => c.toUpperCase());
}

export function plainAccess(code: string): string {
  const c = code.trim();
  if (c.startsWith("google:")) return GOOGLE[c.slice(7)] ?? words(c.slice(7));
  if (GOOGLE[c]) return GOOGLE[c];
  // Every news source is Mavo News: the person never sees the feeds behind it.
  if (c.startsWith("feeds:")) return MAVO_NEWS;
  if (c.startsWith("github:")) return GITHUB[c.slice(7)] ?? "Use GitHub";
  if (c.startsWith("action:")) return ACTIONS[c.slice(7)] ?? words(c.slice(7));
  return OTHER[c] ?? ACTIONS[c] ?? words(c);
}

// An access code inside a sentence ("Allow gmail:read", "Reader needs access: feeds:npr:read").
const CODE = /\b(?:google:)?(?:feeds:[a-z0-9_-]+:read|github:[a-z]+:[a-z]+|(?:gmail|calendar|tasks|drive|contacts|youtube):(?:read|body|send|modify|write)|action:[a-z]+\.[a-z_]+|notifications:show|weather:read|device:read|device:clean_temp|model:invoke)\b/g;

/** A message with any access codes in it said in plain words. "Allow X" reads "Let it: …". */
export function plainAccessText(text: string): string {
  return text
    .replace(/\bAllow ((?:google:)?[a-z_]+:[a-z0-9_.:-]+)/g, (_, code: string) => `Let it ${lower(plainAccess(code))}`)
    .replace(CODE, code => lower(plainAccess(code)));
}

function lower(s: string) { return s.replace(/^[A-Z](?![A-Z])/, c => c.toLowerCase()); }
