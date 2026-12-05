import type { Reminder } from '../types';

interface Port {
  watch: (cursor: string, signal: AbortSignal) => Promise<{cursor:string; reminders:Reminder[]}>;
  changed: (reminders: Reminder[]) => Promise<void>;
  error: () => void;
}

/** Continuous authenticated requests; idle browser interval throttling isn't the delivery clock.
 * Timed polling remains a recovery path. Closing the window aborts the outstanding request.
 */
export function startReminderWatch(port: Port): () => void {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let wake: (() => void) | undefined;
  void (async () => {
    let cursor = '', retry = 1000;
    while (!controller.signal.aborted) {
      try {
        const value = await port.watch(cursor, controller.signal);
        if (controller.signal.aborted) break;
        if (!value || typeof value.cursor !== 'string' || !Array.isArray(value.reminders)) throw Error('Invalid alert snapshot');
        cursor = value.cursor;
        await port.changed(value.reminders);
        retry = 1000;
      } catch {
        if (controller.signal.aborted) break;
        port.error();
        await new Promise<void>(resolve => { wake = resolve; timer = setTimeout(resolve, retry); });
        wake = undefined;
        retry = Math.min(retry * 2, 30_000);
      }
    }
  })();
  return () => { controller.abort(); clearTimeout(timer); wake?.(); };
}
