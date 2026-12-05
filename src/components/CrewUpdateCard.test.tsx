import { renderToStaticMarkup } from 'react-dom/server';
import { expect,it } from 'vitest';
import { CrewUpdateCard,updateAccessReady } from './CrewUpdateCard';
import { emptyRule } from './ActionAccessEditor';
import type { CrewUpdate } from '../lib/crewUpdates';

const proposal={required:[{id:'google:calendar:write',connected:true,granted:false}],actions:[{operation:'calendar.create',rule:emptyRule()}]} as CrewUpdate;
it('requires both the exact capability and an enabled action policy',()=>{
  expect(updateAccessReady(proposal,[],{})).toBe(false);
  expect(updateAccessReady(proposal,['google:calendar:write'],{'calendar.create':emptyRule()})).toBe(false);
  expect(updateAccessReady(proposal,['google:calendar:write'],{'calendar.create':{...emptyRule(),enabled:true}})).toBe(true);
});
it('never treats Crew permission as provider consent or an override of a workspace denial',()=>{
  const rules={'calendar.create':{...emptyRule(),enabled:true}};
  expect(updateAccessReady({...proposal,required:[{...proposal.required[0],granted:true,connected:false}]},[],rules)).toBe(false);
  expect(updateAccessReady({...proposal,required:[{...proposal.required[0],granted:true,blocked:'Access revoked'}]},[],rules)).toBe(false);
});
it('renders a pending review without granting or executing anything',()=>{
  const html=renderToStaticMarkup(<CrewUpdateCard crewId="fixture" id="proposal"/>);
  expect(html).toContain('Review Crew update');
  expect(html).toContain('Preparing the review');
  expect(html).not.toContain('Run now');
});
