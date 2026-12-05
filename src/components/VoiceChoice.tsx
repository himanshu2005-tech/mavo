import { Play, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { hearSample, isNatural, pickVoice, stopSpeaking, windowsVoices, type VoiceState } from "../lib/voice";
import { Switch } from "./CrewSetupCard";

type Listed = { name: string; lang: string; natural: boolean };

/** Its voices, the natural-sounding ones first, English before others, at most a few. */
export function voiceList(voices: Pick<SpeechSynthesisVoice, "name" | "lang">[]): Listed[] {
  const english = voices.filter(v => v.lang.toLowerCase().startsWith("en"));
  return (english.length ? english : voices)
    .map(v => ({ name: v.name, lang: v.lang, natural: isNatural(v) }))
    .sort((a, b) => Number(b.natural) - Number(a.natural))
    .slice(0, 8);
}

/** "Microsoft Aria Online (Natural) - English (United States)" -> "Aria". */
const short = (name: string) => name.replace(/^Microsoft\s+/i, "").replace(/\s*(Online|Desktop)?\s*(\(Natural\))?\s*-.*$/i, "").trim() || name;

/** How Mavo sounds reading an alert aloud: one of Windows' own voices, each heard before
 *  choosing, and in Settings how loud and fast, and whether new alerts are read on their own. */
export function VoiceChoice({ full = false }: { full?: boolean }) {
  const [now, setNow] = useState<VoiceState | null>(null);
  const [voices, setVoices] = useState<Listed[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [hearing, setHearing] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    api.voice().then(v => { if (alive) setNow(v); }).catch(() => { if (alive) setError("Could not load voice settings."); });
    void windowsVoices().then(v => { if (alive) setVoices(voiceList(v)); });
    return () => { alive = false; stopSpeaking(); };
  }, []);
  async function change(edit: Partial<VoiceState>) {
    if (!now) return;
    setNow({ ...now, ...edit });
    try { setNow(await api.setVoice(edit)); } catch (e) { setError(e instanceof Error ? e.message : "Could not change it."); }
  }
  function hear(name: string) {
    if (!now) return;
    if (hearing === name) { stopSpeaking(); setHearing(null); return; }
    setHearing(name);
    void hearSample(now, name, s => { if (s !== "speaking") setHearing(h => (h === name ? null : h)); });
  }
  if (!now) return error ? <p className="knowledge-note">{error}</p> : null;
  const chosen = pickVoice(voices, now.voice)?.name;
  return <div className="memory-effort voice-choice">
    <p className="memory-effort-title">Voice</p>
    <p className="memory-effort-note">Who reads your alerts aloud. Windows' own voices; the natural-sounding ones are first.</p>
    {voices.length ? <div className="voice-people" role="radiogroup" aria-label="Whose voice">
      {voices.map(v => <div key={v.name} className="voice-person" data-on={chosen === v.name || undefined}>
        <button type="button" role="radio" aria-checked={chosen === v.name} onClick={() => void change({ voice: v.name })}>
          <b>{short(v.name)}</b><span>{v.natural ? "Natural · " : ""}{v.lang}</span></button>
        <button type="button" className="voice-hear" aria-label={hearing === v.name ? `Stop ${short(v.name)}` : `Hear ${short(v.name)}`} onClick={() => hear(v.name)}>
          {hearing === v.name ? <Square size={11} /> : <Play size={12} />}</button>
      </div>)}
    </div> : <p className="memory-effort-note">No voices found on this computer. Windows can add them in Settings, Time &amp; language, Speech.</p>}
    {full && <div className="voice-tune">
      <label>Loudness<input type="range" min={0.1} max={1} step={0.05} value={now.volume} aria-label="Loudness"
        onChange={e => setNow({ ...now, volume: Number(e.target.value) })} onPointerUp={() => void change({ volume: now.volume })} onKeyUp={() => void change({ volume: now.volume })} />
        <small>{Math.round(now.volume * 100)}%</small></label>
      <label>Speed<input type="range" min={0.6} max={1.6} step={0.05} value={now.speed} aria-label="Speed"
        onChange={e => setNow({ ...now, speed: Number(e.target.value) })} onPointerUp={() => void change({ speed: now.speed })} onKeyUp={() => void change({ speed: now.speed })} />
        <small>{now.speed.toFixed(2)}×</small></label>
      <div className="voice-auto"><span>Read new alerts aloud</span><Switch on={now.auto} onChange={auto => void change({ auto })} /></div>
    </div>}
    {error && <p className="memory-effort-state" data-tone="bad" role="alert">{error}</p>}
  </div>;
}
