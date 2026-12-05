import { useEffect, useRef, useState } from "react";
import { Eye, EyeOff, MousePointerClick } from "lucide-react";
import { api, type BrowserLive as Live } from "../lib/api";
import "../browser-live.css";

const WATCH = "mavo-watch-browser";
const EVERY = 600; // ms between looks while shown
const host = (url?: string) => { try { return url ? new URL(url).host : ""; } catch { return url ?? ""; } };
const remembered = () => { try { return localStorage.getItem(WATCH) !== "off"; } catch { return true; } };

/** Watch the Crew work in Mavo's browser while it runs: its page, live, with what it is doing
 *  ("Clicking “Page 3”") and the element outlined on the page itself. Looking only; nothing here
 *  acts on the page. Shows nothing while the Crew is not using the browser. */
export function BrowserLive({ crewId }: { crewId: string }) {
  const [watching, setWatching] = useState(remembered);
  const [live, setLive] = useState<Live | null>(null);
  const [frame, setFrame] = useState<string | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    if (!watching) return;
    let on = true, timer = 0;
    const look = async () => {
      if (!on) return;
      if (!document.hidden) {
        try {
          const now = await api.browserLive(crewId, seq.current);
          if (!on) return;
          setLive(now);
          if (now.frame) { seq.current = now.seq ?? 0; setFrame(now.frame); }
          if (!now.open) { seq.current = 0; setFrame(null); }
        } catch { /* the next look tries again */ }
      }
      if (on) timer = window.setTimeout(() => void look(), EVERY);
    };
    void look();
    return () => { on = false; window.clearTimeout(timer); };
  }, [crewId, watching]);

  function toggle() {
    const next = !watching;
    setWatching(next);
    try { localStorage.setItem(WATCH, next ? "on" : "off"); } catch { /* optional */ }
  }

  if (!watching) return <button type="button" className="browser-live-show btn-quiet" onClick={toggle}><Eye size={13} />Watch it in the browser</button>;
  if (!live?.open) return null;
  return <section className="browser-live" aria-label="Mavo's browser, live">
    <header>
      <span className="browser-live-dot" aria-hidden="true" />
      <b>Live</b>
      <span className="browser-live-where" title={live.url}>{live.title || host(live.url)}<span> · {host(live.url)}</span></span>
      <button type="button" className="btn-quiet" onClick={toggle} aria-label="Stop watching the browser"><EyeOff size={13} /></button>
    </header>
    <div className="browser-live-screen">
      {frame
        ? <img src={`data:image/jpeg;base64,${frame}`} alt={`Mavo's browser showing ${live.title || host(live.url)}`} draggable={false} />
        : <p>Connecting to the browser…</p>}
    </div>
    <p className="browser-live-doing" role="status" aria-live="polite" data-busy={!!live.busy}>
      <MousePointerClick size={13} aria-hidden="true" />{live.doing ?? "Looking at the page"}
    </p>
  </section>;
}
