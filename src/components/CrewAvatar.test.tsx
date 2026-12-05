import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { CrewAvatar } from './CrewAvatar';
import { crewIdentityState, identityMembers, identityPositions } from '../lib/crewIdentity';
import type { CrewAgent, CrewInstance } from '../types';

const agent=(key:string):CrewAgent=>({ id:`db-${key}`, key, crew_id:'c', name:key, role:'Research', instructions:'Read sources', route_id:null, status:'active', runtime_state:'waiting', checkpoint:null, definition:{}, execution:{} });
const crew=(count:number,over:Partial<CrewInstance>={}):CrewInstance=>({id:'c',name:'Research Desk',status:'active',is_running:true,runtime_state:'waiting',agents:Array.from({length:count},(_,i)=>agent(`role-${i}`)),...over} as CrewInstance);
const html=(c:CrewInstance)=>renderToStaticMarkup(<CrewAvatar crew={c}/>);

it('a Crew is a stable living sculpture composed of its real members',()=>{
  const output=html(crew(3));
  expect(output).toContain('living-identity agent-bot crew-avatar');
  expect(output).toContain('<title>Research Desk</title>');
  expect(output).toContain('data-members="3"');
  expect(output).not.toMatch(/<filter|<animate/);
  expect(html(crew(1,{is_running:false}))).toContain('data-state="stopped"');
  expect(html(crew(1,{question:'Choose a source'}))).toContain('data-state="needs"');
});

it('keeps identity through renaming, reordering and draft activation',()=>{
  const c=crew(3), expected=identityMembers(c).map(m=>m.seed);
  expect(identityMembers({...c,name:'Renamed',agents:[...c.agents!].reverse().map(a=>({...a,id:'new-db-'+a.key,name:'Renamed '+a.key}))}).map(m=>m.seed)).toEqual(expected);
  const draft={...c,status:'draft',agents:[],configuration_plan:{draft:{composition:{agents:c.agents}}}} as unknown as CrewInstance;
  expect(identityMembers(draft).map(m=>m.seed)).toEqual(expected);
  expect(identityMembers(draft).every(m=>m.state==='idle')).toBe(true);
  const paths=(value:CrewInstance)=>html(value).match(/ d="[^"]+"/g);
  expect(paths({...c,name:'Renamed',agents:[...c.agents!].reverse()})).toEqual(paths(c));
  expect(paths({...c,agents:c.agents!.slice(0,1)})).not.toEqual(paths(c));
});

it('real membership wins over an old proposed composition and excludes retired members',()=>{
  const c=crew(2,{configuration_plan:{composition:{agents:[agent('old')]}} as unknown as CrewInstance['configuration_plan']});
  c.agents![1].status='retired';
  expect(identityMembers(c).map(m=>m.key)).toEqual(['role-0']);
  expect(html(c)).not.toContain('data-member="old"');
});

it('legacy Crew have one fallback, not fictional workers from an old draft',()=>{
  const c=crew(0,{configuration_plan:{composition:{agents:[agent('old')]}} as unknown as CrewInstance['configuration_plan']});
  expect(identityMembers(c)).toHaveLength(1);
  expect(identityMembers(c)[0].key).toBe('legacy');
});

it('shows only the member actually working, never all teammates',()=>{
  const c=crew(3,{runtime_state:'running'});c.agents![1].runtime_state='working';
  expect(identityMembers(c).map(m=>m.state)).toEqual(['ready','working','ready']);
  const single=crew(1,{runtime_state:'running'});
  expect(identityMembers(single)[0].state).toBe('working');
});

it('a stopped/paused parent fences stale busy members, while blocked and done stay distinct',()=>{
  const c=crew(3);c.agents![0].runtime_state='working';c.agents![1].runtime_state='blocked';c.agents![2].runtime_state='done';
  expect(identityMembers(c).map(m=>m.state)).toEqual(['working','needs','done']);
  expect(identityMembers({...c,is_running:false}).map(m=>m.state)).toEqual(['stopped','stopped','stopped']);
  expect(identityMembers({...c,status:'paused'}).every(m=>m.state==='stopped')).toBe(true);
  expect(crewIdentityState({...c,is_running:false},'working')).toBe('stopped');
});

it('keeps positions inside the tile for any number of members',()=>{
  for(let count=1;count<=8;count++) {
    expect(identityPositions(count)).toHaveLength(count);
    for(const [x,y,size] of identityPositions(count)) {
      expect(x-size/2).toBeGreaterThanOrEqual(0);expect(y-size/2).toBeGreaterThanOrEqual(0);
      expect(x+size/2).toBeLessThanOrEqual(64);expect(y+size/2).toBeLessThanOrEqual(65);
    }
  }
});

it('keeps a finished one-time Crew done, rather than looking like ongoing or stale work',()=>{
  const c=crew(2,{is_running:false,configuration_plan:{finished:true} as unknown as CrewInstance['configuration_plan']});
  c.agents![0].runtime_state='working';
  expect(crewIdentityState(c)).toBe('done');
  expect(identityMembers(c).every(m=>m.state==='done')).toBe(true);
});

it('retains a meaningful blocked state for a single worker and a waiting-for-user parent',()=>{
  const c=crew(1,{question:'Choose a source'});
  expect(identityMembers(c)[0].state).toBe('needs');
  expect(crewIdentityState({...c,cycle:{question:'Choose a source',status:'running'} as CrewInstance['cycle']})).toBe('needs');
});

it('is decorative by default and explicitly nameable',()=>{
  expect(html(crew(1))).toContain('aria-hidden="true"');
  expect(renderToStaticMarkup(<CrewAvatar crew={crew(3)} label="Research team"/>)).toContain('aria-label="Research team"');
});

it('is one of eight plain shapes, fixed by its id',async()=>{
  const { shapeOf, SHAPES } = await import('./LivingIdentity');
  expect(Object.keys(SHAPES)).toHaveLength(8);
  expect(shapeOf('crew:a')).toBe(shapeOf('crew:a'));
  expect(new Set(Array.from({length:40},(_,i)=>shapeOf(`crew:${i}`))).size).toBeGreaterThan(5);
  expect(html(crew(1))).toContain(`data-shape="${shapeOf('crew:c')}"`);
});
