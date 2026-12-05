import { LoaderCircle, Minus, Plus, SlidersHorizontal, Square, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { onSpeaking, speakText, stopSpeaking, type Speaking, type VoiceState } from "../lib/voice";
import { Switch } from "./CrewSetupCard";

const round = (n: number) => Math.round(n * 100) / 100;

/** Reading an alert aloud, from the alert: Read aloud or Stop, and under its sliders button
 *  how loud and how fast, and whether new alerts are read on their own. */
export function AlertVoice({ text }: { text: string }) {
  const [speaking, setSpeaking] = useState<Speaking>("idle");
  const [open, setOpen] = useState(false);
  const [voice, setVoice] = useState<VoiceState | null>(null);
  useEffect(() => onSpeaking(setSpeaking), []);
  useEffect(() => { if (open && !voice) void api.voice().then(setVoice).catch(() => undefined); }, [open, voice]);
  const busy = speaking === "speaking";
  async function tune(edit: Partial<Pick<VoiceState, "volume" | "speed" | "auto">>) {
    if (!voice) return;
    setVoice({ ...voice, ...edit });
    try { setVoice(await api.setVoice(edit)); } catch { /* kept as shown; tried again next change */ }
  }
  const step = (field: "volume" | "speed", by: number, min: number, max: number) =>
    voice && void tune({ [field]: round(Math.min(max, Math.max(min, voice[field] + by))) });
  return <>
    <button className="toast-icon" data-on={busy || undefined} aria-label={busy ? "Stop reading" : "Read aloud"} title={busy ? "Stop" : "Read aloud"}
      onClick={() => busy ? stopSpeaking() : void speakText(text)}>
      {busy ? <Square size={12} /> : <Volume2 size={14} />}
    </button>
    <button className="toast-icon" aria-label="Voice options" aria-expanded={open} title="Voice options" onClick={() => setOpen(v => !v)}><SlidersHorizontal size={13} /></button>
    {open && <div className="alert-voice" role="group" aria-label="Voice options">
      {voice ? <>
        <div className="alert-voice-row"><span>Loudness</span>
          <button type="button" aria-label="Softer" onClick={() => step("volume", -0.1, 0.1, 1)}><Minus size={12} /></button>
          <b>{Math.round(voice.volume * 100)}%</b>
          <button type="button" aria-label="Louder" onClick={() => step("volume", 0.1, 0.1, 1)}><Plus size={12} /></button></div>
        <div className="alert-voice-row"><span>Speed</span>
          <button type="button" aria-label="Slower" onClick={() => step("speed", -0.1, 0.6, 1.6)}><Minus size={12} /></button>
          <b>{voice.speed.toFixed(1)}×</b>
          <button type="button" aria-label="Faster" onClick={() => step("speed", 0.1, 0.6, 1.6)}><Plus size={12} /></button></div>
        <div className="alert-voice-row"><span>Read new alerts aloud</span><Switch on={voice.auto} onChange={auto => void tune({ auto })} /></div>
      </> : <LoaderCircle size={13} className="animate-spin" />}
    </div>}
    {speaking === "unavailable" && <span className="alert-voice-note" role="status">No voice on this computer</span>}
  </>;
}
