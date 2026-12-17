import { useEffect, useState, type KeyboardEvent } from "react";
import { SCREENS } from "../screens";
import { AppWindow, Arrow } from "../ui";

export const TOUR = [
  { id: "map", step: "Home", title: "Your agents, at a glance.", body: "Mavo opens on a map: you in the middle, your agents around you. Each one says when it runs and whether it’s working, waiting, or needs you.", points: ["Green: running on its schedule", "Amber: it has a question for you", "The tray menu works even with Mavo closed"] },
  { id: "chat", step: "Ask", title: "Describe it in a sentence.", body: "Tell Mavo Core what you want looked after. It proposes a Crew and shows each agent, what it will read, what it may change, and when it runs.", points: ["Tested on made-up data before it touches yours", "A critic checks the plan", "Nothing runs until you press Turn it on"] },
  { id: "connect", step: "Connect", title: "Sign in on each app’s own site.", body: "Mavo never sees your passwords. Each card lists what agents could read and change there, and connecting one gives no agent access by itself.", points: ["Google, Notion, GitHub; Slack soon", "WhatsApp links with a QR code, like WhatsApp Web", "Disconnect any time"] },
  { id: "rules", step: "Rules", title: "Every action, in plain words.", body: "Each thing an agent could do is listed with one sentence about what it does, tagged Read or Changes. Set a default, then decide per Crew.", points: ["Off, Ask first, or Allowed", "Deleting files and running scripts always ask", "Groups explained: Notes are your .md notes; Files are any file"] },
  { id: "report", step: "Results", title: "See what it did, and what it touched.", body: "Every run leaves a short report in What happened, with what it read and anything it changed. Reply, or ask about it, right there.", points: ["Routine updates are gathered into one summary", "Questions and problems come at once", "On your desktop, or in Telegram"] },
] as const;

export function Tour() {
  const [at, setAt] = useState(() => Math.max(0, TOUR.findIndex(t => `#${t.id}` === (typeof window === "undefined" ? "" : window.location.hash))));
  useEffect(() => {
    history.replaceState(null, "", `#${TOUR[at].id}`);
    document.getElementById(`tour-tab-${at}`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [at]);
  const step = TOUR[at];
  const Screen = SCREENS[step.id];
  function go(n: number) { setAt((n + TOUR.length) % TOUR.length); }
  function onKey(event: KeyboardEvent) {
    const keys: Record<string, number> = { ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1, Home: 0, End: TOUR.length - 1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    const next = (keys[event.key] + TOUR.length) % TOUR.length;
    go(next);
    document.getElementById(`tour-tab-${next}`)?.focus();
  }
  return <main id="main" className="tour">
    <section className="content tour-head">
      <span className="eyebrow">The tour</span>
      <h1>Mavo, <em>before you install it.</em></h1>
      <p>Five screens, as they look in the app. The names and messages are made up.</p>
    </section>
    <section className="content tour-body">
      <div className="tour-steps" role="tablist" aria-label="Tour steps" aria-orientation="vertical">
        {TOUR.map((t, i) => <button key={t.id} id={`tour-tab-${i}`} role="tab" aria-selected={i === at} aria-controls="tour-panel" tabIndex={i === at ? 0 : -1} onClick={() => go(i)} onKeyDown={onKey}>
          <span className="tour-n">{String(i + 1).padStart(2, "0")}</span><span className="tour-step">{t.step}</span><span className="tour-title">{t.title}</span>
        </button>)}
      </div>
      <div className="tour-panel" id="tour-panel" role="tabpanel" aria-labelledby={`tour-tab-${at}`}>
        <div className="tour-shot" key={step.id}><AppWindow caption={step.title}><Screen /></AppWindow></div>
        <div className="tour-text">
          <h2>{step.title}</h2>
          <p>{step.body}</p>
          <ul>{step.points.map(p => <li key={p}>{p}</li>)}</ul>
          <div className="tour-nav">
            <button className="button ghost" onClick={() => go(at - 1)}>Back</button>
            {at < TOUR.length - 1 ? <button className="button primary" onClick={() => go(at + 1)}>Next: {TOUR[at + 1].step} <Arrow /></button> : <a className="button primary" href="/download/">Get Mavo <Arrow /></a>}
          </div>
        </div>
      </div>
    </section>
  </main>;
}
