/** The desktop card asks the main window to open a Crew through shared storage (both windows are
 *  the same app, so they share it). A request is only honoured for a short while. */
export const OPEN_CREW = "mavo-open-crew";

export function takeOpenCrew(now = Date.now()): string | null {
  try {
    const raw = localStorage.getItem(OPEN_CREW);
    if (!raw) return null;
    localStorage.removeItem(OPEN_CREW);
    const value = JSON.parse(raw) as { id?: string; at?: number };
    return value.id && value.at && now - value.at < 30000 ? value.id : null;
  } catch { return null; }
}

/** The alert window asks the main window to open a page (Resources, to set up Telegram). */
export const OPEN_PAGE = "mavo-open-page";

export function takeOpenPage(now = Date.now()): string | null {
  try {
    const raw = localStorage.getItem(OPEN_PAGE);
    if (!raw) return null;
    localStorage.removeItem(OPEN_PAGE);
    const value = JSON.parse(raw) as { page?: string; at?: number };
    return value.page && value.at && now - value.at < 30000 ? value.page : null;
  } catch { return null; }
}

/** A message typed on one of Mavo's own alerts (not an agent's): the main window sends it to
 *  Mavo in a new chat. Kept briefly, taken once. */
export const OPEN_ASK = "mavo-open-ask";
export function takeOpenAsk(now = Date.now()): string | null {
  try {
    const raw = localStorage.getItem(OPEN_ASK);
    if (!raw) return null;
    localStorage.removeItem(OPEN_ASK);
    const value = JSON.parse(raw) as { text?: unknown; at?: unknown };
    return typeof value.text === "string" && typeof value.at === "number" && now - value.at < 60_000 && value.text.trim() ? value.text : null;
  } catch { return null; }
}
