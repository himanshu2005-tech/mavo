import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { AgentAccessPanel, permissionSummary } from './AgentAccessPanel';
import type { CrewInstance } from '../types';
import { emptyRule } from './ActionAccessEditor';

const policy = { operation:'browser.click',label:'Click element',group:'Browser',provider:'local',
  available:true,authorized:true,read_only:false,requires_review:false,arguments_schema:{},
  rule:{...emptyRule(),enabled:true,ask:true},confirmation:'every_time' as const };

it('distinguishes allowed access, confirmation and disconnected providers',()=>{
  expect(permissionSummary(policy)).toBe('Ask every time');
  expect(permissionSummary({...policy,rule:{...policy.rule,ask:false},confirmation:'automatic'})).toBe('Uses saved access');
  expect(permissionSummary({...policy,authorized:false})).toBe('Not allowed');
  expect(permissionSummary({...policy,available:false})).toBe('Connection needed');
  expect(permissionSummary({...policy,confirmation:'mandatory'})).toBe('Confirmation required');
  expect(permissionSummary({...policy,confirmation:'first_runs'})).toBe('First-run confirmation');
});

it('has a simple purpose, resources and permissions structure without granting anything',()=>{
  const crew={id:'crew',name:'Watcher',responsibilities:'Check a status',trigger_type:'interval',review_interval_minutes:300,
    permissions:['model:invoke','device:read'],agents:[]} as unknown as CrewInstance;
  const html=renderToStaticMarkup(<AgentAccessPanel crew={crew} onSettings={()=>{}}/>);
  for(const label of ['Purpose','Resources','Actions &amp; confirmation','Check a status','Loading saved permissions'])expect(html).toContain(label);
  expect(html).not.toContain('Tools &amp; action tags');
  expect(html).not.toContain('role="switch"');
});
