import { expect, it } from 'vitest';
import { canRevealScene, sceneTiming, SceneEntranceSession } from './sceneEntrance';

const ready = { motion: true, glass: true, hidden: false, accessible: false, focused: false };
it('permits one decorative entrance only when presentation and accessibility allow it',()=>{
  expect(canRevealScene(ready)).toBe(true);
  for(const over of [{motion:false},{glass:false},{hidden:true},{accessible:true},{focused:true}])expect(canRevealScene({...ready,...over})).toBe(false);
});
it('keeps slow drawing finite and uses the saved Quick/Calm pace',()=>{
  expect(sceneTiming('quick')).toEqual({draw:2200,step:160,total:2840});
  expect(sceneTiming('calm')).toEqual({draw:3000,step:220,total:3880});
  for(const pace of ['quick','calm'] as const) {
    const timing=sceneTiming(pace);
    expect(timing.total).toBe(timing.draw+4*timing.step);
    expect(timing.total).toBeLessThan(4000);
  }
});
it('continues one absolute clock across startup, setup, workspace and StrictMode remounts',()=>{
  const scene=new SceneEntranceSession();
  expect(scene.begin(0,'quick')?.elapsed).toBe(0);
  expect(scene.begin(700,'calm')).toEqual({...sceneTiming('quick'),elapsed:700});
  expect(scene.begin(1700,'quick')?.elapsed).toBe(1700);
  expect(scene.begin(2840,'quick')).toBeNull();
  expect(scene.begin(6000,'quick')).toBeNull();
});
it('never replays after interaction, Off/Solid, hidden windows or accessibility cancellation',()=>{
  const scene=new SceneEntranceSession();scene.begin(100,'quick');scene.finish();
  expect(scene.begin(200,'quick')).toBeNull();
});
it('opens sheets without another line drawing, using only bounded sequential panel fades',()=>{
  expect(sceneTiming('quick','sheet')).toEqual({draw:0,step:160,total:640});
});
