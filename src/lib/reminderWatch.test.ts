import {afterEach, expect, it, vi} from 'vitest';
import { startReminderWatch } from './reminderWatch';

afterEach(() => vi.useRealTimers());

it('receives new snapshots continuously without a polling interval and aborts on close', async () => {
  let finish!: (value: {cursor:string;reminders:[]}) => void;
  const watch = vi.fn().mockResolvedValueOnce({cursor:'one', reminders:[]})
    .mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const changed = vi.fn(async () => {});
  const stop = startReminderWatch({watch, changed, error:vi.fn()});
  await vi.waitFor(() => expect(watch).toHaveBeenCalledTimes(2));
  expect(watch.mock.calls[1][0]).toBe('one');
  expect(changed).toHaveBeenCalledTimes(1);
  const signal = watch.mock.calls[1][1] as AbortSignal;
  stop(); expect(signal.aborted).toBe(true);
  finish({cursor:'late', reminders:[]});
  await Promise.resolve();
  expect(changed).toHaveBeenCalledTimes(1);
});

it('backs off on failure without disabling the independent polling fallback', async () => {
  vi.useFakeTimers();
  const watch = vi.fn().mockRejectedValueOnce(Error('offline')).mockImplementation(() => new Promise(() => {}));
  const error = vi.fn();
  const stop = startReminderWatch({watch, changed:vi.fn(), error});
  await Promise.resolve(); expect(error).toHaveBeenCalledOnce();
  await vi.advanceTimersByTimeAsync(999); expect(watch).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1); expect(watch).toHaveBeenCalledTimes(2);
  stop();
});

it('rejects malformed snapshots and cancels reconnect timers on teardown', async () => {
  vi.useFakeTimers();
  const changed = vi.fn(), error = vi.fn();
  const watch = vi.fn().mockResolvedValue({cursor:'one', reminders:null});
  const stop = startReminderWatch({watch, changed, error});
  await Promise.resolve(); expect(error).toHaveBeenCalledOnce();
  expect(changed).not.toHaveBeenCalled();
  stop(); await vi.advanceTimersByTimeAsync(60_000);
  expect(watch).toHaveBeenCalledTimes(1);
});
