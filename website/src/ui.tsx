import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

export function Arrow({ down = false }: { down?: boolean }) {
  return <svg className={down ? "arrow down" : "arrow"} viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4 10h12m-5-5 5 5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

/** The Mavo symbol: a square-cut M, and above it one small block for the Core its agents report to. */
export function Mark() {
  return <svg viewBox="0 0 32 32" aria-hidden="true"><path fill="currentColor" d="M4 28V9h6.5L16 17.5 21.5 9H28v19h-5.5V18.5L16 27l-6.5-8.5V28z" /><path className="mark-core" d="M13 3h6v5h-6z" /></svg>;
}

/** Small line icons for the app illustrations (24px grid, stroke). */
const PATHS: Record<string, string> = {
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zm9 3-4.3-4.3",
  menu: "M4 7h16M4 12h16M4 17h16",
  mail: "M3 6h18v12H3zM3 7l9 6 9-6",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  check: "M5 12.5l4.5 4.5L19 7.5",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
  send: "M4 12 20 4l-6 16-3-7z",
  bolt: "M13 3 5 14h6l-1 7 8-11h-6z",
  globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18",
  cpu: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  cloud: "M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 10.5 3.8 3.8 0 0 0 7 18z",
  note: "M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h5",
  folder: "M3 6h7l2 2h9v11H3z",
  chat: "M4 5h16v11H9l-5 4z",
  history: "M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4M12 8v4l3 2",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2",
  feed: "M5 19a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM4 11a9 9 0 0 1 9 9M4 4a16 16 0 0 1 16 16",
  plus: "M12 5v14M5 12h14",
  phone: "M8 3h8v18H8zM11 18h2",
  terminal: "M4 5h16v14H4zM7 10l3 2-3 2M12 15h5",
  window: "M3 5h18v14H3zM3 9h18",
  repo: "M6 3h12v15H8a2 2 0 0 0 0 4h10M6 3v17",
  sparkle: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6",
};
export function Icon({ name, size = 16 }: { name: keyof typeof PATHS | string; size?: number }) {
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name] ?? PATHS.sparkle} /></svg>;
}

/**
 * A desktop window drawn at a fixed design size (1180 × 720) and scaled to fit its column, so
 * the illustration looks the same on a phone as on a monitor. It is a picture: hidden from
 * assistive tech, and described by its caption.
 */
export const DESIGN_WIDTH = 1180;
export function AppWindow({ title = "Mavo", caption, children, height = 720 }: { title?: string; caption: string; children: ReactNode; height?: number }) {
  const outer = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = outer.current;
    if (!el) return;
    const fit = () => setScale(Math.min(1, el.clientWidth / DESIGN_WIDTH));
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const s = scale ?? 1;
  return <figure className="app-figure">
    <div ref={outer} className="app-frame" style={{ height: scale === null ? undefined : height * s + 34 * s, visibility: scale === null ? "hidden" : undefined }}>
      <div className="app-window" aria-hidden="true" inert style={{ width: DESIGN_WIDTH, height: height + 34, transform: `scale(${s})` }}>
        <div className="app-titlebar"><span className="app-title"><span className="app-title-mark"><Mark /></span>{title}</span><span className="app-controls"><i /><i /><i /></span></div>
        <div className="app-body" style={{ height }}>{children}</div>
      </div>
    </div>
    <figcaption><span>Illustration · not a live session</span>{caption}</figcaption>
  </figure>;
}

/** The app's top bar: logo, search, status and the round icons. */
export function AppTop({ status = "Connected", alert }: { status?: string; alert?: string }) {
  return <div className="m-top">
    <span className="m-logo"><Mark /></span><b className="m-word">Mavo</b>
    <span className="m-search"><Icon name="search" size={14} />Find an agent, account or action</span>
    <span className="m-top-right">
      {alert && <span className="m-alert"><i />{alert}</span>}
      <span className="m-status"><i />{status}</span>
      <Icon name="calendar" /><Icon name="history" /><Icon name="gear" /><Icon name="chat" />
    </span>
  </div>;
}
