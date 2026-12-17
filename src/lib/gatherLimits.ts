/** The limits an agent's setup chose for what each run reads (backend gather_limits.py), said
 *  as a person would: "Today to 7 days ahead", "Last 24 hours · Mom, Ravi", "#general". */
export type GatherLimits = Record<string, Record<string, unknown>>;

const days = (n: number, word: string) => n === 0 ? "today" : n === 1 ? (word === "ahead" ? "tomorrow" : "yesterday") : `${n} days ${word}`;
const hours = (h: number) => h % 24 === 0 ? (h === 24 ? "last day" : `last ${h / 24} days`) : `last ${h} hour${h === 1 ? "" : "s"}`;

function window(l: Record<string, unknown>): string | null {
  const past = l.past_days as number | undefined, next = l.next_days as number | undefined;
  if (past !== undefined || next !== undefined) {
    const from = days(past ?? 0, "ago"), to = days(next ?? 0, "ahead");
    return from === to ? from : `${from} to ${to}`;
  }
  if (typeof l.day === "string") return l.day;
  if (typeof l.last_hours === "number") return hours(l.last_hours);
  if (typeof l.on === "string") return `on ${l.on}`;
  if (l.from_day || l.to_day) return `${l.from_day ?? "…"} to ${l.to_day ?? "…"}`;
  return null;
}

/** One source's limits in a few words, or null when it has none. */
export function limitsLine(source: string, limits: GatherLimits | undefined): string | null {
  const l = limits?.[source];
  if (!l) return null;
  const parts: string[] = [];
  const w = window(l);
  if (source === "whatsapp") {
    parts.push(hours(typeof l.last_hours === "number" ? l.last_hours : 24));
    if (Array.isArray(l.chats) && l.chats.length) parts.push(l.chats.join(", "));
    if (l.groups === false) parts.push("no groups");
  } else if (source === "slack") {
    if (l.channel) parts.push("#" + String(l.channel).replace(/^#/, ""));
    if (l.query) parts.push(`"${l.query}"`);
    parts.push(days(typeof l.past_days === "number" ? l.past_days : 1, "ago") + " on");
  } else if (source === "notion") {
    parts.push(`"${l.query}"`);
  } else {
    if (w) parts.push(w);
    if (l.from_address) parts.push("from " + l.from_address);
    if (l.subject) parts.push(`subject "${l.subject}"`);
    if (l.query) parts.push(`"${l.query}"`);
    if (l.unread) parts.push("unread");
  }
  const text = parts.join(" · ");
  return text ? text[0].toUpperCase() + text.slice(1) : null;
}

/** An access row's key ("google.calendar", "whatsapp") as the source its limits are kept under. */
export const sourceOf = (key: string) => key.startsWith("google.") ? key.slice(7) : key;
