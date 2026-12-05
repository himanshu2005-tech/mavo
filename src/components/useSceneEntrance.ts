import { useLayoutEffect, useRef } from 'react';
import { motionEnabled, useMotionPreferences } from '../lib/motionPreferences';
import { effectiveMaterial, useMaterialPreferences } from '../lib/materialPreferences';
import { canRevealScene, SceneEntranceSession, workspaceEntrance } from '../lib/sceneEntrance';

/** One interruptible startup clock; small sheets never redraw the workspace ribbon. */
export function useSceneEntrance(kind: 'workspace' | 'sheet' = 'workspace') {
  const element = useRef<SVGSVGElement>(null);
  const local = useRef<SceneEntranceSession | null>(null);
  if (!local.current) local.current = new SceneEntranceSession();
  useLayoutEffect(() => {
    const art = element.current, host = art?.parentElement;
    if (!art || !host) return;
    const motion = useMotionPreferences.getState(), material = useMaterialPreferences.getState();
    const accessible = window.matchMedia?.('(prefers-contrast: more)').matches || window.matchMedia?.('(forced-colors: active)').matches;
    const focus = document.activeElement;
    const session = kind === 'workspace' ? workspaceEntrance : local.current!;
    if (!canRevealScene({ motion: motionEnabled(motion.preferences, motion.systemReduced), glass: effectiveMaterial(material.material, material.reducedTransparency) === 'glass', hidden: document.hidden, accessible: !!accessible, focused: !!focus && focus !== document.body && host.contains(focus) })) { session.finish(); return; }

    const timing = session.begin(performance.now(), motion.preferences.pace, kind);
    if (!timing) return;
    const previous = ['--scene-duration', '--scene-step', '--scene-elapsed'].map(key => [key, host.style.getPropertyValue(key)]);
    host.style.setProperty('--scene-duration', `${timing.draw}ms`);
    host.style.setProperty('--scene-step', `${timing.step}ms`);
    host.style.setProperty('--scene-elapsed', `${timing.elapsed}ms`);
    host.dataset.glassEntrance = 'true';
    art.dataset.reveal = 'true';
    let finished = false;
    let fallback: ReturnType<typeof setTimeout>;
    const finish = (complete = true) => {
      if (finished) return;
      finished = true;
      if (complete) session.finish();
      delete host.dataset.glassEntrance;
      delete art.dataset.reveal;
      clearTimeout(fallback);
    };
    const reveal = () => finish();
    const ended = (event: AnimationEvent) => {
      if (!['mavo-ribbon-unfurl', 'mavo-glass-arrive'].includes(event.animationName)) return;
      const pending = host.getAnimations({ subtree: true }).some(a =>
        a instanceof CSSAnimation && ['mavo-ribbon-unfurl', 'mavo-glass-arrive'].includes(a.animationName) && ['running', 'paused', 'pending'].includes(a.playState));
      if (!pending) finish();
    };
    const hidden = () => { if (document.hidden) finish(); };
    // Any intentional interaction reveals every control now, before its normal handler runs.
    host.addEventListener('pointerdown', reveal, { capture: true, passive: true });
    host.addEventListener('focusin', reveal, { capture: true });
    host.addEventListener('keydown', reveal, { capture: true });
    host.addEventListener('animationend', ended);
    document.addEventListener('visibilitychange', hidden);
    const unMotion = useMotionPreferences.subscribe(state => { if (!motionEnabled(state.preferences, state.systemReduced)) finish(); });
    const unMaterial = useMaterialPreferences.subscribe(state => { if (effectiveMaterial(state.material, state.reducedTransparency) !== 'glass') finish(); });
    // Missing CSS, disabled animation or a suspended compositor cannot leave an entrance pending.
    fallback = setTimeout(reveal, timing.total - timing.elapsed + 150);
    return () => {
      finish(false); unMotion(); unMaterial();
      host.removeEventListener('pointerdown', reveal, true);
      host.removeEventListener('focusin', reveal, true);
      host.removeEventListener('keydown', reveal, true);
      host.removeEventListener('animationend', ended);
      document.removeEventListener('visibilitychange', hidden);
      for (const [key, value] of previous) {
        if (value) host.style.setProperty(key, value); else host.style.removeProperty(key);
      }
    };
  }, [kind]);
  return element;
}
