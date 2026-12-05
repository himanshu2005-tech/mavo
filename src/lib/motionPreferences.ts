import { create } from "zustand";

export interface MotionPreferences {
  mode: "subtle" | "off";
  pace: "quick" | "calm";
  typing: boolean;
  replies: boolean;
}
export const DEFAULT_MOTION: Readonly<MotionPreferences> = Object.freeze({ mode: "subtle", pace: "quick", typing: true, replies: true });
export const MOTION_KEY = "mavo-motion-v1";

/** UI-only configuration. Never store keystrokes, message text or account data here. */
export function parseMotionPreferences(raw: string | null): MotionPreferences {
  try {
    const value: unknown = raw && raw.length < 1024 ? JSON.parse(raw) : null;
    if (!value || typeof value !== "object") return { ...DEFAULT_MOTION };
    const v = value as Partial<MotionPreferences>;
    return { mode: v.mode === "off" ? "off" : "subtle", pace: v.pace === "calm" ? "calm" : "quick", typing: typeof v.typing === "boolean" ? v.typing : true, replies: typeof v.replies === "boolean" ? v.replies : true };
  } catch { return { ...DEFAULT_MOTION }; }
}

export function motionEnabled(preferences: MotionPreferences, systemReduced: boolean): boolean {
  return preferences.mode !== "off" && !systemReduced;
}
export const useMotionPreferences = create<{ preferences: MotionPreferences; systemReduced: boolean; storageError: string | null }>(() => ({ preferences: { ...DEFAULT_MOTION }, systemReduced: false, storageError: null }));

function apply(preferences: MotionPreferences, systemReduced: boolean) {
  const enabled = motionEnabled(preferences, systemReduced);
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    root.dataset.motion = enabled ? "on" : "off";
    root.dataset.typingMotion = enabled && preferences.typing ? "on" : "off";
    root.style.setProperty("--motion-control", enabled ? preferences.pace === "quick" ? "120ms" : "200ms" : "0ms");
    root.style.setProperty("--motion-panel", enabled ? preferences.pace === "quick" ? "160ms" : "240ms" : "0ms");
    if (!enabled) document.getAnimations?.().forEach(animation => {
      // Switching Off never waits for an in-flight native animation to end.
      try { animation.finish(); } catch { animation.cancel(); }
    });
  }
  useMotionPreferences.setState({ preferences, systemReduced });
}

export function setMotionPreferences(change: Partial<MotionPreferences>) {
  const current = useMotionPreferences.getState();
  const next = parseMotionPreferences(JSON.stringify({ ...current.preferences, ...change }));
  let storageError: string | null = null;
  try { localStorage.setItem(MOTION_KEY, JSON.stringify(next)); } catch { storageError = "Motion changes apply in this window, but could not be saved on this computer."; }
  useMotionPreferences.setState({ storageError });
  apply(next, current.systemReduced);
}

let dispose: (() => void) | null = null;
/** One subscription per window; StrictMode and previews can safely initialize this again. */
export function startMotionPreferences(): () => void {
  if (dispose) return dispose;
  let raw: string | null = null;
  try { raw = localStorage.getItem(MOTION_KEY); } catch { useMotionPreferences.setState({ storageError: "Saved motion settings could not be read. Defaults apply in this window." }); }
  const media = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  apply(parseMotionPreferences(raw), media?.matches ?? false);
  const systemChanged = () => apply(useMotionPreferences.getState().preferences, media?.matches ?? false);
  const storageChanged = (event: StorageEvent) => {
    if (event.key === MOTION_KEY || event.key === null) apply(parseMotionPreferences(event.newValue), media?.matches ?? false);
  };
  media?.addEventListener?.("change", systemChanged);
  window.addEventListener("storage", storageChanged);
  dispose = () => { media?.removeEventListener?.("change", systemChanged); window.removeEventListener("storage", storageChanged); dispose = null; };
  return dispose;
}

export function useMotionSettings() {
  const preferences = useMotionPreferences(s => s.preferences);
  const systemReduced = useMotionPreferences(s => s.systemReduced);
  const storageError = useMotionPreferences(s => s.storageError);
  return { preferences, systemReduced, storageError, enabled: motionEnabled(preferences, systemReduced), duration: preferences.pace === "quick" ? .16 : .24 };
}
