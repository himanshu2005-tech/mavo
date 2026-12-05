import { describe, it, expect } from 'vitest';
import { ApiError } from './api';
import { SessionStartup, SESSION_MISSES_ALLOWED, SESSION_STARTUP_GRACE_MS } from './sessionStartup';
const status = {ready: true};
describe('startup readiness (no account)', () => {
  it('keeps a brief local connection failure in loading', () => {
    let now = 0; const startup = new SessionStartup(() => now);
    for (now = 0; now < 3000; now += 500) {
      expect(startup.failure(new ApiError('Failed to fetch',0))).toEqual({phase:'checking',status:null,error:null});
    }
    expect(startup.success(status)).toEqual({phase:'ready',status,error:null});
  });
  it('shows a bounded actionable failure and supports a fresh retry', () => {
    let now = 0; const startup = new SessionStartup(() => now);
    now = SESSION_STARTUP_GRACE_MS;
    expect(startup.failure(new ApiError('Failed to fetch',0))).toMatchObject({phase:'unavailable',status:null});
    expect(startup.failure(new ApiError('Failed to fetch',0)).error).not.toContain('Failed to fetch');
    startup.retry();
    expect(startup.failure(new ApiError('Failed to fetch',0)).phase).toBe('checking');
    expect(startup.success(status).phase).toBe('ready');
  });
  it('does not hide authorization or malformed response errors as warm-up', () => {
    const startup = new SessionStartup(() => 0);
    expect(startup.failure(new ApiError('Session rejected',401))).toMatchObject({phase:'unavailable',error:'Session rejected'});
    expect(() => startup.success({ready:'yes'} as unknown as {ready:boolean})).toThrow('not ready');
  });
  it('recovers after a later run of connection failures', () => {
    const startup = new SessionStartup(() => 0); startup.success(status);
    for (let n = 1; n < SESSION_MISSES_ALLOWED; n++) startup.failure(new ApiError('Offline',0));
    expect(startup.failure(new ApiError('Offline',0))).toMatchObject({phase:'unavailable',status:null});
    expect(startup.success(status).status?.ready).toBe(true);
  });

  it('keeps the workspace on screen through a slow check while an agent keeps Mavo busy', () => {
    // One slow check took the workspace off the screen and back: what the person was typing
    // was lost and they landed in the agent they had opened last.
    const startup = new SessionStartup(() => 0);
    const ready = startup.success(status);
    expect(startup.failure(new ApiError('Request timed out',0))).toBe(ready);  // the same state: nothing re-mounts
    expect(startup.failure(new ApiError('Busy',503))).toBe(ready);
    expect(startup.success(status).phase).toBe('ready');
    expect(startup.failure(new ApiError('Request timed out',0))).toMatchObject({phase:'ready'});  // counted afresh
  });
});
