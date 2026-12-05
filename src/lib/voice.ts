import { api } from "./api";
import { spokenText } from "./reportFormat";

/** How Mavo sounds reading aloud: which of Windows' voices ("" = its most natural one), how loud
 *  and fast, and whether new alerts are read on their own. Kept by the backend, so the desktop
 *  alert and the app agree. Windows speaks: nothing is downloaded, nothing to license. */
export interface VoiceState { voice: string; volume: number; speed: number; auto: boolean }

export type Speaking = "idle" | "speaking" | "unavailable";

let now: Speaking = "idle";
const listeners = new Set<(s: Speaking) => void>();

/** Whatever is reading aloud, wherever it started (an alert read on its own, or its button). */
export function onSpeaking(listener: (s: Speaking) => void): () => void {
  listeners.add(listener);
  listener(now);
  return () => { listeners.delete(listener); };
}

function told(onState: (s: Speaking) => void = () => undefined) {
  return (s: Speaking) => { now = s; listeners.forEach(l => l(s)); onState(s); };
}

/** Windows' voices once it has listed them (the list arrives a moment after start). */
export function windowsVoices(): Promise<SpeechSynthesisVoice[]> {
  const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
  if (!synth) return Promise.resolve([]);
  const listed = synth.getVoices();
  if (listed.length) return Promise.resolve(listed);
  return new Promise(done => {
    const finish = () => { synth.removeEventListener("voiceschanged", finish); done(synth.getVoices()); };
    synth.addEventListener("voiceschanged", finish);
    window.setTimeout(finish, 1500);
  });
}

/** Whether a voice is one of Windows' newer, more natural ones. */
export const isNatural = (v: Pick<SpeechSynthesisVoice, "name">) => /natural|neural/i.test(v.name);

/** The voice to use: the one chosen, else the most natural English one, else Windows' default. */
export function pickVoice<V extends Pick<SpeechSynthesisVoice, "name" | "lang">>(voices: V[], chosen: string): V | undefined {
  const english = voices.filter(v => v.lang.toLowerCase().startsWith("en"));
  return voices.find(v => v.name === chosen) ?? english.find(isNatural) ?? english.find(v => /online/i.test(v.name)) ?? english[0] ?? voices[0];
}

/** Stops whatever is being read aloud. */
export function stopSpeaking() {
  if (typeof window !== "undefined") window.speechSynthesis?.cancel();
  told()("idle");
}

/** Reads text aloud in the person's chosen voice, loudness and speed. */
export async function speakText(text: string, onStateGiven?: (s: Speaking) => void, state?: VoiceState) {
  const onState = told(onStateGiven);
  if (typeof window === "undefined" || !("speechSynthesis" in window)) { onState("unavailable"); return; }
  window.speechSynthesis.cancel();
  const settings = state ?? await api.voice().catch(() => null) ?? { voice: "", volume: 1, speed: 1, auto: false };
  const words = spokenText(text);
  if (!words) { onState("idle"); return; }
  const utterance = new SpeechSynthesisUtterance(words);
  const voice = pickVoice(await windowsVoices(), settings.voice);
  if (voice) utterance.voice = voice;
  utterance.rate = settings.speed;
  utterance.volume = Math.min(1, settings.volume);
  utterance.onstart = () => onState("speaking");
  utterance.onend = () => onState("idle");
  utterance.onerror = e => onState(e.error !== "canceled" && e.error !== "interrupted" ? "unavailable" : "idle");
  window.speechSynthesis.speak(utterance);
}

/** A voice's sample line, to hear it before choosing. */
export function hearSample(state: VoiceState, voice: string, onState?: (s: Speaking) => void) {
  return speakText("Hi, it's Mavo. Rahul replied about Friday, and I've put it on your calendar.", onState, { ...state, voice });
}
