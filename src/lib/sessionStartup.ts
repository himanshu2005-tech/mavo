import { ApiError } from './api';

export const SESSION_STARTUP_GRACE_MS = 8000;
export const SESSION_STARTUP_RETRY_MS = 500;
export const SESSION_POLL_MS = 5000;
export type SessionState = {
  phase: 'checking' | 'ready' | 'unavailable';
  status: { ready: boolean } | null;
  error: string | null;
};
export const initialSessionState = (): SessionState => ({phase: 'checking', status: null, error: null});

/** An unreachable backend is not an authoritative logout. Never clear account data here. */
/** Checks in a row that may fail, once working, before the workspace gives way to "not
 *  responding": one slow check while an agent kept the backend busy took the whole workspace
 *  off the screen and back, losing what the person was typing and landing them in an agent. */
export const SESSION_MISSES_ALLOWED = 3;

export class SessionStartup {
  private started: number;
  private confirmed = false;
  private last: SessionState | null = null;
  private misses = 0;
  constructor(private now: () => number = Date.now) { this.started = now(); }
  retry() { this.started = this.now(); this.confirmed = false; this.last = null; this.misses = 0; }
  success(status: { ready: boolean }): SessionState {
    if (status?.ready !== true) {
      throw new Error('Mavo is not ready yet. Retry the connection.');
    }
    this.confirmed = true;
    this.misses = 0;
    this.last = {phase: 'ready', status, error: null};
    return this.last;
  }
  failure(error: unknown): SessionState {
    // Working already: a missed check keeps the workspace as it is (same state, nothing
    // unmounted) until several in a row have failed.
    if (this.confirmed && this.last && ++this.misses < SESSION_MISSES_ALLOWED) return this.last;
    const transient = error instanceof ApiError && [0, 502, 503, 504].includes(error.status);
    if (!this.confirmed && transient && this.now() - this.started < SESSION_STARTUP_GRACE_MS) return initialSessionState();
    return {phase: 'unavailable', status: null, error: transient
      ? 'Mavo’s local service is not responding yet. Retry, or restart Mavo if this continues. Your saved data has not been removed.'
      : error instanceof Error ? error.message : 'Could not reach Mavo. Retry the connection.'};
  }
}
