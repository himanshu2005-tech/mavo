import { MavoMark } from "./MavoMark";
import type { About } from "./AboutYou";

/** How Mavo will open a chat, from what the person has said so far: it changes as they type. */
export function greeting(about: About, hour = new Date().getHours()): string {
  const name = about.name.trim() || "there";
  const part = hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  if (about.tone === "Short and direct") return `Hi ${name}. What needs doing?`;
  if (about.tone === "Detailed") return `Good ${part}, ${name}. Tell me what you'd like looked after. I'll plan it step by step and tell you what each helper will do before it starts.`;
  return `Hi ${name}! Good to meet you. What can I look after for you today?`;
}

/** What Mavo will remember about them, as short tags. */
export function knownTags(about: About): string[] {
  const language = (about.language ?? "").trim();
  return [
    about.role.trim(),
    about.place.trim() && `In ${about.place.trim()}`,
    about.hours.trim() && `Busy: ${about.hours.trim()}`,
    language && !/^english$/i.test(language) && `Replies in ${language}`,
  ].filter((t): t is string => !!t);
}

/** A live preview of Mavo's first words, on setup's About step. */
export function GreetingPreview({ about }: { about: About }) {
  const tags = knownTags(about);
  return <figure className="setup-preview" aria-label="How Mavo will talk to you">
    <figcaption>How Mavo will talk to you</figcaption>
    <div className="setup-preview-chat">
      <span className="setup-preview-face"><MavoMark size={14} /></span>
      <p className="setup-preview-bubble" aria-live="polite">{greeting(about)}</p>
    </div>
    {tags.length > 0 && <ul className="setup-preview-tags" aria-label="Mavo will remember">{tags.map(t => <li key={t}>{t}</li>)}</ul>}
  </figure>;
}

/** First things to hand Mavo: picking one puts it in the chat when setup ends, to send or change. */
export const FIRST_JOBS = [
  { key: "inbox", label: "My inbox", ask: "Watch my inbox and tell me when something needs a reply." },
  { key: "day", label: "My day", ask: "Every morning, tell me what's on my calendar and what's due today." },
  { key: "news", label: "News I follow", ask: "Every evening, send me a short news digest about: " },
  { key: "site", label: "A website I check", ask: "Check this website every day and tell me when it changes: " },
  { key: "files", label: "My files", ask: "Read my saved files and remind me before any dates in them." },
];

export function FirstJob({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  const picked = FIRST_JOBS.find(j => j.ask === value);
  return <section className="ob-workplace setup-first" aria-labelledby="setup-first-title">
    <h2 id="setup-first-title">What should Mavo look after first?</h2>
    <p className="ob-line">Optional. It'll be waiting in the chat when setup ends, for you to send or change.</p>
    <div className="about-you-ideas" role="radiogroup" aria-label="First things to look after">
      {FIRST_JOBS.map(j => <button key={j.key} type="button" role="radio" aria-checked={picked?.key === j.key} data-on={picked?.key === j.key || undefined}
        className="toast-chip about-chip" onClick={() => onChange(picked?.key === j.key ? "" : j.ask)}>{j.label}</button>)}
    </div>
    <textarea className="form-control setup-first-ask" rows={2} maxLength={2000} value={value} onChange={e => onChange(e.target.value)}
      placeholder="Or say it in your own words, e.g. remind me to pay rent on the 1st" aria-label="What Mavo should look after first" />
  </section>;
}
