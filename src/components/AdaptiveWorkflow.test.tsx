import {renderToStaticMarkup} from 'react-dom/server';
import {expect,it} from 'vitest';
import {AdaptiveWorkflow,adaptiveSteps} from './AdaptiveWorkflow';
import type {AdaptiveWorkflowState} from '../types';

const state:AdaptiveWorkflowState={revision:2,decisions:4,outcome:'partial',verification:'model_reported',
  steps:[{id:'mail',title:'Search older tickets',tool:'gmail.search',depends_on:[],status:'done'},
    {id:'event',title:'Check travel date',tool:'calendar.search',depends_on:['mail'],status:'blocked'}],
  events:[{kind:'replan',revision:2,reason:'The first sender search returned no results.'}]};

it('shows a run-only graph with actual outcomes and revision reasons',()=>{
  const html=renderToStaticMarkup(<AdaptiveWorkflow state={state}/>);
  for(const text of ['Task-only approach','saved routine and access are unchanged','Search older tickets','Check travel date','Blocked','first sender search','not independent proof'])expect(html).toContain(text);
  expect(html).not.toContain('data-active="true"');
  expect(html).not.toContain('role="switch"');
  expect(adaptiveSteps(state)[1].uses).toEqual(['mail']);
});

it('only marks a recorded running step active during a live run',()=>{
  const live={...state,steps:[{...state.steps[0],status:'running'}]};
  expect(renderToStaticMarkup(<AdaptiveWorkflow state={live} running/>)).toContain('data-active="true"');
  expect(renderToStaticMarkup(<AdaptiveWorkflow state={live}/>)).not.toContain('data-active="true"');
});

it('keeps simple legacy runs quiet when no strategy was proposed',()=>{
  expect(renderToStaticMarkup(<AdaptiveWorkflow state={{...state,steps:[],events:[]}}/>)).toBe('');
});

it('labels a persistent member strategy as a run plan without pretending proposals executed',()=>{
  const html=renderToStaticMarkup(<AdaptiveWorkflow state={{...state,mode:'agent',outcome:'awaiting_review',steps:[{...state.steps[0],status:'proposed'}]}}/>);
  expect(html).toContain('Run plan');
  expect(html).toContain('awaiting review');
  expect(html).toContain('changes have not executed');
  expect(html).not.toContain('Task-only approach');
  expect(html).not.toContain('data-active="true"');
});
