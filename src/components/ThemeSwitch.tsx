import { Monitor, Moon, Sun } from "lucide-react";
import type { ThemeChoice } from "../lib/theme";
import { useTheme } from "./ThemeProvider";

const CHOICES: { id: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { id: "auto", label: "Match Windows", Icon: Monitor },
  { id: "light", label: "Light", Icon: Sun },
  { id: "dark", label: "Dark", Icon: Moon },
];

/** Light, dark, or as Windows is: three small buttons, from the first screen of setup on. The
 *  same choice as Settings → Appearance (ThemeProvider), so either place changes both. */
export function ThemeSwitch() {
  const { theme, setTheme } = useTheme();
  return <div className="theme-switch segmented" role="group" aria-label="Theme">
    {CHOICES.map(({ id, label, Icon }) =>
      <button key={id} type="button" aria-pressed={theme === id} aria-label={label} title={label} onClick={() => setTheme(id)}>
        <Icon size={14} aria-hidden="true" />
      </button>)}
  </div>;
}
