import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  applyStyle, applyTheme, chooseStyle, chooseTheme, resolveTheme, storedStyle, storedTheme,
  STYLE_KEY, THEME_KEY, type ResolvedTheme, type StyleChoice, type ThemeChoice,
} from "../lib/theme";

export type ThemeState = {
  /** What the person chose: Match Windows, Light or Dark. */
  theme: ThemeChoice;
  /** What is showing now: Light or Dark ("auto" resolved against Windows). */
  resolved: ResolvedTheme;
  /** The look: Swiss or Calm. */
  style: StyleChoice;
  setTheme: (choice: ThemeChoice) => void;
  setStyle: (choice: StyleChoice) => void;
};

const ThemeContext = createContext<ThemeState | null>(null);

/** One owner for how Mavo looks. It keeps `data-theme` and `data-style` on the page in step with
 *  the person's choice, follows Windows while on "Match Windows", and follows a change made in
 *  another Mavo window (the desktop button's window reads the same saved choice). `startTheme`
 *  has already applied both before the first frame, so nothing flashes. */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeChoice>(storedTheme);
  const [style, setStyleState] = useState<StyleChoice>(storedStyle);
  const [resolved, setResolved] = useState<ResolvedTheme>(() => resolveTheme(storedTheme()));

  useEffect(() => {
    applyTheme(theme);
    setResolved(resolveTheme(theme));
    if (theme !== "auto") return;
    const windows = window.matchMedia?.("(prefers-color-scheme: dark)");
    const follow = () => { applyTheme("auto"); setResolved(resolveTheme("auto")); };
    windows?.addEventListener?.("change", follow);
    return () => windows?.removeEventListener?.("change", follow);
  }, [theme]);

  useEffect(() => { applyStyle(style); }, [style]);

  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === THEME_KEY) setThemeState(storedTheme());
      if (event.key === STYLE_KEY) setStyleState(storedStyle());
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);

  const setTheme = useCallback((choice: ThemeChoice) => { chooseTheme(choice); setThemeState(choice); }, []);
  const setStyle = useCallback((choice: StyleChoice) => { chooseStyle(choice); setStyleState(choice); }, []);
  const value = useMemo(() => ({ theme, resolved, style, setTheme, setStyle }), [theme, resolved, style, setTheme, setStyle]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

/** How Mavo looks, and the way to change it. Only inside ThemeProvider. */
export function useTheme(): ThemeState {
  const value = useContext(ThemeContext);
  if (!value) throw new Error("useTheme is used outside ThemeProvider");
  return value;
}
