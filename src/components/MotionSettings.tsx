import { Activity } from "lucide-react";
import { setMotionPreferences, useMotionSettings } from "../lib/motionPreferences";

export function MotionSettings() {
  const { preferences, systemReduced, storageError } = useMotionSettings();
  return <section className="list-card motion-settings" aria-label="Motion settings">
    <div className="list-row"><Activity size={19} aria-hidden="true" /><div className="min-w-0 flex-1"><h2>Motion</h2><p>Small feedback, immediate controls. Never delays typing or actions.</p></div><div className="segmented" role="group" aria-label="Interface motion">{(["subtle", "off"] as const).map(mode => <button key={mode} type="button" aria-pressed={preferences.mode === mode} onClick={() => setMotionPreferences({ mode })}>{mode === "subtle" ? "Subtle" : "Off"}</button>)}</div></div>
    <div className="motion-options"><div className="motion-option-speed"><label htmlFor="motion-pace">Speed</label><select id="motion-pace" className="field" value={preferences.pace} disabled={preferences.mode === "off" || systemReduced} onChange={e => setMotionPreferences({ pace: e.target.value as "quick" | "calm" })}><option value="quick">Quick</option><option value="calm">Calm</option></select></div>
      <label><span>Typing feedback<small>Soft letter formation and a quiet input highlight.</small></span><input type="checkbox" checked={preferences.typing} disabled={preferences.mode === "off" || systemReduced} onChange={e => setMotionPreferences({ typing: e.target.checked })} /></label>
      <label><span>Reveal new replies<small>Show the full reply immediately when off.</small></span><input type="checkbox" checked={preferences.replies} disabled={preferences.mode === "off" || systemReduced} onChange={e => setMotionPreferences({ replies: e.target.checked })} /></label>
    </div><p className="motion-system-note">{systemReduced ? "Windows reduced motion is enabled. Animations are paused." : storageError ? "Always respects Windows reduced motion." : "Always respects Windows reduced motion. Changes are saved on this computer."}</p>{storageError && <p className="motion-system-note" role="status">{storageError}</p>}
  </section>;
}
