import { MemoryEffort, type MemorySearch } from "./MemoryEffort";
import { VoiceChoice } from "./VoiceChoice";

/** Setup's few questions about the person (kept as facts every agent and Mavo Core use). */
export interface About { name: string; role: string; place: string; tone: string; hours: string; language?: string; want?: string }

const ROLES = ["Student", "Working", "Freelancer", "Running a business"];
const TONES = ["Short and direct", "Friendly", "Detailed"];

/** A few basics, so Mavo speaks and works for this person: their name (needed), what they do,
 *  where they are, how they like to be spoken to, and when they work. Tap a choice or type. */
export function AboutYou({ value, onChange, onMemory }: { value: About; onChange: (next: About) => void; onMemory?: (now: MemorySearch) => void }) {
  const set = (field: keyof About, v: string) => onChange({ ...value, [field]: v });
  const chips = (field: "role" | "tone", options: string[]) => <div className="about-you-ideas" role="radiogroup">
    {options.map(o => <button key={o} type="button" role="radio" aria-checked={value[field] === o} data-on={value[field] === o || undefined}
      className="toast-chip about-chip" onClick={() => set(field, value[field] === o ? "" : o)}>{o}</button>)}
  </div>;
  return <div className="about-you">
    <label className="about-you-field">What should Mavo call you?
      <input className="form-control" maxLength={80} value={value.name} onChange={e => set("name", e.target.value)} placeholder="Your name, as you sign emails" autoFocus />
    </label>
    <div className="about-you-field">What do you do?
      {chips("role", ROLES)}
      {!ROLES.includes(value.role) && value.role !== "" && <input className="form-control" maxLength={120} value={value.role} onChange={e => set("role", e.target.value)} />}
      {value.role === "" && <input className="form-control" maxLength={120} value="" onChange={e => set("role", e.target.value)} placeholder="Or say it, e.g. CS student at IIT" />}
    </div>
    <div className="about-you-field">How should Mavo talk to you?
      {chips("tone", TONES)}
    </div>
    <div className="about-you-row">
      <label className="about-you-field">Where are you?
        <input className="form-control" maxLength={120} value={value.place} onChange={e => set("place", e.target.value)} placeholder="Your city" />
      </label>
      <label className="about-you-field">When are you busy?
        <input className="form-control" maxLength={200} value={value.hours} onChange={e => set("hours", e.target.value)} placeholder="e.g. classes 9 to 4, Mon to Fri" />
      </label>
      <label className="about-you-field">Which language?
        <input className="form-control" maxLength={60} value={value.language ?? ""} onChange={e => set("language", e.target.value)} placeholder="English" />
      </label>
    </div>
    <MemoryEffort onStatus={onMemory} />
    <VoiceChoice />
  </div>;
}
