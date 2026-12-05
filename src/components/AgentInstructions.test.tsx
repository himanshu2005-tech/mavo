import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { AgentInstructions, instructionText } from './AgentInstructions';
import { ConfigurationDiff } from './ConversationActivity';
import type { CrewInstance } from '../types';
import type { ConfigEdit } from '../lib/orchestration';

const edit:ConfigEdit={id:'e',crew_id:'a',scope:'persistent',status:'applied',base_version:0,version:1,
  diff:[{field:'responsibilities',label:'Instructions',before:'Send a nudge',after:'Read important mail and summarize it'}],
};
it('shows the new instructions as readable text instead of squeezing a label beside two long prompts',()=>{
  const html=renderToStaticMarkup(<ConfigurationDiff edit={edit}/>);
  expect(html).toContain('Updated instructions');
  expect(html).toContain('Previous instructions');
  expect(html).toContain('Read important mail and summarize it');
  expect(html).toContain('all future runs');
  expect(html).not.toContain('<span>Instructions</span>');
});
it('uses canonical changes and supports existing diff-only responses',()=>{
  expect(instructionText(edit)).toBe('Read important mail and summarize it');
  expect(instructionText({...edit,changes:{responsibilities:'Next-run text'}})).toBe('Next-run text');
  expect(instructionText(null)).toBe('');
});
it('keeps a closed instruction editor unfocusable and does not fetch during rendering',()=>{
  const crew={id:'a',name:'Planner',trigger_type:'interval'} as CrewInstance;
  const html=renderToStaticMarkup(<AgentInstructions crew={crew} open={false} onClose={()=>{}} onSaved={()=>{throw Error('No work in render');}} onRun={async()=>{throw Error('No execution in render');}}/>);
  expect(html).toContain('inert');
  expect(html).toContain('aria-hidden="true"');
});
