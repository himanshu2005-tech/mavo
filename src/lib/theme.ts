export type ThemeChoice = "auto" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";
/** The look: Swiss (grid, rules, one red) or Calm (soft and minimal, violet). */
export type StyleChoice = "swiss" | "calm";
/** One existing violet accent over neutral black/white surfaces. No alternate theme store. */
export type AccentChoice = "violet";

export const THEME_KEY = "mavo-theme";
export const STYLE_KEY = "mavo-style";
export const DEFAULT_STYLE: StyleChoice = "swiss";

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key: string, value: string | null) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch { /* the choice just will not be remembered */ }
}

export function storedTheme(): ThemeChoice {
  const value = read(THEME_KEY);
  return value === "light" || value === "dark" ? value : "auto";
}

export function storedStyle(): StyleChoice {
  const value = read(STYLE_KEY);
  return value === "calm" || value === "swiss" ? value : DEFAULT_STYLE;
}

/** What "auto" means right now: Windows' own light or dark. */
export function resolveTheme(choice: ThemeChoice = storedTheme()): ResolvedTheme {
  if (choice !== "auto") return choice;
  return window.matchMedia?.("(prefers-color-scheme: dark)")?.matches === false ? "light" : "dark";
}

/** Light or Dark. "Auto" follows Windows, and keeps following it while the app is open. */
export function applyTheme(choice: ThemeChoice = storedTheme()) {
  document.documentElement.dataset.theme = resolveTheme(choice);
  document.documentElement.dataset.lgTheme = document.documentElement.dataset.theme;
}

export function applyStyle(choice: StyleChoice = storedStyle()) {
  document.documentElement.dataset.style = choice;
}

export function applyAccent(choice: AccentChoice = "violet") {
  document.documentElement.dataset.accent = choice;
}

export function chooseTheme(choice: ThemeChoice) {
  write(THEME_KEY, choice === "auto" ? null : choice);
  applyTheme(choice);
}

export function chooseStyle(choice: StyleChoice) {
  write(STYLE_KEY, choice === DEFAULT_STYLE ? null : choice);
  applyStyle(choice);
}

/** Called once per window before anything is drawn, so the first frame already has the right
 *  theme and style. Keeping them in step afterwards is the ThemeProvider's job. */
export function startTheme() {
  applyTheme();
  applyStyle();
  applyAccent();
}
