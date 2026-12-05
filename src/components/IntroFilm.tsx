import { CalendarDays, Github, ListChecks, Mail, Newspaper, Send, type LucideIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMotionSettings } from "../lib/motionPreferences";
import { THREAD_PATH } from "./GlassBackdrop";
import { MavoMark } from "./MavoMark";

/** Shown once, when setup ends: about thirteen seconds on the problem Mavo solves, told with
 *  the thread from the background. Your day is scattered; the thread ties it together; agents
 *  run along it; it all folds into the M, and the app is there. Skippable; never shown when
 *  the person turned motion off. */
const SOURCES: { icon: LucideIcon; label: string; at: [number, number]; count: string }[] = [
  { icon: Mail, label: "Mail", at: [14, 22], count: "12" },
  { icon: CalendarDays, label: "Calendar", at: [78, 16], count: "3" },
  { icon: ListChecks, label: "Tasks", at: [70, 70], count: "8" },
  { icon: Github, label: "GitHub", at: [26, 58], count: "5" },
  { icon: Newspaper, label: "News", at: [46, 12], count: "24" },
  { icon: Send, label: "Telegram", at: [88, 48], count: "2" },
];
const SCENES = [
  { at: 0, line: "Your day is scattered across a dozen places." },
  { at: 2300, line: "New mail. A meeting to move. A task you forgot. All day." },
  { at: 5200, line: "Mavo ties it together." },
  { at: 7800, line: "Your agents read, plan and act, in the background." },
  { at: 10400, line: "You stay in charge." },
];
const LENGTH = 13200;
const ease = [.16, 1, .3, 1] as const;

export function IntroFilm({ onDone }: { onDone: () => void }) {
  const { enabled } = useMotionSettings();
  const [scene, setScene] = useState(0);
  const path = useRef<SVGPathElement>(null);
  const [points, setPoints] = useState<[number, number][]>([]);
  useEffect(() => {
    if (!enabled) { onDone(); return; }
    const timers = SCENES.slice(1).map((s, i) => window.setTimeout(() => setScene(i + 1), s.at));
    timers.push(window.setTimeout(onDone, LENGTH));
    const skip = (e: KeyboardEvent) => { if (e.key === "Escape" || e.key === "Enter") onDone(); };
    window.addEventListener("keydown", skip);
    return () => { timers.forEach(window.clearTimeout); window.removeEventListener("keydown", skip); };
  }, [enabled, onDone]);
  // Where each source sits on the thread once it is tied in (in % of the screen).
  useEffect(() => {
    const line = path.current;
    if (!line) return;
    const total = line.getTotalLength();
    setPoints(SOURCES.map((_, i) => { const p = line.getPointAtLength(total * (.16 + i * .135)); return [p.x / 14.4, p.y / 10]; }));
  }, []);
  const tied = scene >= 2 && scene < 4 && points.length > 0;
  const folded = scene >= 4;
  const pulses = useMemo(() => [0, .5, 1, 1.5, 2], []);
  if (!enabled) return null;
  return <motion.div className="film" role="dialog" aria-label="Welcome to Mavo" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .6 }}>
    <svg className="film-thread" viewBox="0 0 1440 1000" preserveAspectRatio="none" aria-hidden="true">
      <motion.path ref={path} d={THREAD_PATH} fill="none" className="film-line"
        initial={{ pathLength: 0, opacity: 0 }}
        animate={folded ? { pathLength: 0, opacity: 0 } : { pathLength: 1, opacity: scene === 1 ? .35 : 1 }}
        transition={{ duration: folded ? 1.2 : 2.2, ease }} />
      <motion.path d={THREAD_PATH} fill="none" className="film-glow" initial={{ pathLength: 0 }} animate={{ pathLength: folded ? 0 : scene >= 2 ? 1 : 0 }} transition={{ duration: 1.6, ease }} />
      {scene === 3 && pulses.map(delay => <circle key={delay} r="7" className="film-pulse">
        <animateMotion dur="2.4s" begin={`${delay * .5}s`} repeatCount="indefinite" path={THREAD_PATH} />
      </circle>)}
    </svg>
    {SOURCES.map(({ icon: Icon, label, at, count }, i) => {
      const spot = tied ? points[i] : folded ? [50, 46] : at;
      return <motion.div key={label} className="film-source" style={{ left: 0, top: 0 }}
        initial={{ opacity: 0, scale: .6, x: `${at[0]}vw`, y: `${at[1]}vh` }}
        animate={scene === 0 ? { opacity: 0, scale: .6, x: `${at[0]}vw`, y: `${at[1]}vh` }
          : { opacity: folded ? 0 : 1, scale: folded ? .3 : 1, x: `${spot[0]}vw`, y: `${spot[1]}vh`, rotate: scene === 1 ? [0, -4, 3, 0] : 0 }}
        transition={{ duration: scene === 1 ? 1.1 : 1.3, delay: scene === 1 ? i * .12 : i * .06, ease, rotate: { duration: 2.4, repeat: scene === 1 ? Infinity : 0 } }}>
        <span className="film-chip"><Icon size={18} strokeWidth={1.7} />{label}</span>
        <AnimatePresence>{scene === 1 && <motion.b className="film-count" initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }} transition={{ delay: .5 + i * .18, type: "spring", stiffness: 500, damping: 18 }}>{count}</motion.b>}</AnimatePresence>
      </motion.div>;
    })}
    <AnimatePresence>{folded && <motion.div key="mark" className="film-mark" initial={{ opacity: 0, scale: .4, rotate: -12 }} animate={{ opacity: 1, scale: 1, rotate: 0 }} transition={{ duration: 1.1, ease, delay: .5 }}>
      <MavoMark size={58} />
    </motion.div>}</AnimatePresence>
    <div className="film-words" aria-live="polite">
      <AnimatePresence mode="wait">
        <motion.p key={scene} initial={{ opacity: 0, y: 18, filter: "blur(6px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} exit={{ opacity: 0, y: -12, filter: "blur(6px)" }} transition={{ duration: .7, ease }}>
          {SCENES[scene].line}
        </motion.p>
      </AnimatePresence>
    </div>
    <div className="film-progress" aria-hidden="true"><motion.i initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: LENGTH / 1000, ease: "linear" }} /></div>
    <button type="button" className="film-skip" onClick={onDone}>Skip</button>
  </motion.div>;
}
