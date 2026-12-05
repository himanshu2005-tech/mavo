/** Presentation only: timing never controls task execution, navigation or native input. */
export function sceneTiming(pace: 'quick' | 'calm', kind: 'workspace' | 'sheet' = 'workspace') {
  const draw = kind === 'sheet' ? 0 : pace === 'calm' ? 3000 : 2200;
  const step = pace === 'calm' ? 220 : 160;
  return { draw, step, total: draw + step * 4 };
}
export function canRevealScene(options: { motion: boolean; glass: boolean; hidden: boolean; accessible: boolean; focused: boolean }) {
  return options.motion && options.glass && !options.hidden && !options.accessible && !options.focused;
}

/** A presentation clock shared across startup -> onboarding -> workspace, not user data.
 * Unmounting (including StrictMode's cleanup) must not restart or complete this clock. */
export class SceneEntranceSession {
  private start: number | null = null;
  private timing: ReturnType<typeof sceneTiming> | null = null;
  private complete = false;
  begin(now: number, pace: 'quick' | 'calm', kind: 'workspace' | 'sheet' = 'workspace') {
    if (this.complete) return null;
    if (this.start === null) { this.start = now; this.timing = sceneTiming(pace, kind); }
    const elapsed = Math.max(0, now - this.start);
    if (elapsed >= this.timing!.total) { this.finish(); return null; }
    return { ...this.timing!, elapsed };
  }
  finish() { this.complete = true; }
  /** Only isolated visual fixtures reset the application-window presentation clock. */
  reset() { this.start = null; this.timing = null; this.complete = false; }
}

export const workspaceEntrance = new SceneEntranceSession();
