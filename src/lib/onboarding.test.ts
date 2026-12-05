import {expect,it} from 'vitest';
import {validOnboarding} from './onboarding';

it('accepts persisted setup progress and never interprets missing progress as complete',()=>{
  const value={version:2,step:'providers',revision:0,completed_at:null};
  expect(validOnboarding(value)).toBe(true);
  expect(validOnboarding({...value,step:'about'})).toBe(true);
  expect(validOnboarding({...value,step:'connect'})).toBe(true);
  expect(validOnboarding({...value,step:'welcome'})).toBe(true);  // the first screen again
  expect(validOnboarding({...value,step:'act'})).toBe(true);
  expect(validOnboarding({...value,step:'complete',completed_at:'2026-11-08T00:00:00Z'})).toBe(true);
  for(const wrong of [null,[],{}, {...value,step:'resources'},{...value,revision:-1},
    {...value,version:1},{...value,step:'complete',completed_at:null},{...value,step:'complete',completed_at:'invalid'}]) {
    expect(validOnboarding(wrong)).toBe(false);
  }
});
