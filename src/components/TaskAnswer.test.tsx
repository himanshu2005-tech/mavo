import { expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { TaskAnswer, taskQuestionOpen } from './TaskAnswer';

it('keeps a persisted needs-you question answerable after a worker stops waiting in memory', () => {
  expect(taskQuestionOpen('needs_you', { ask: 'Which date?' })).toBe(true);
  expect(taskQuestionOpen('running', { ask: 'Which date?' })).toBe(true);
  for (const status of ['done','failed','stopped','cancelled']) expect(taskQuestionOpen(status, { ask: 'Which date?' })).toBe(false);
  expect(taskQuestionOpen('running', null)).toBe(false);
  expect(taskQuestionOpen('needs_you', { ask: null })).toBe(false);
});
it('shows loading feedback rather than silently hiding a pending question', () => {
  const html = renderToStaticMarkup(<TaskAnswer runId="run" stepId="step" onAnswered={() => { throw Error('No work during render'); }} />);
  expect(html).toContain('Loading question');
  expect(html).toContain('role="status"');
});
