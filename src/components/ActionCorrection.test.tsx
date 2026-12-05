import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ActionCorrection } from './ActionCorrection';
import { ThoughtCard } from './ThoughtCard';
import { AdaptiveWorkflow } from './AdaptiveWorkflow';

const correction = {
  reason: 'Use the interval that was checked as free.',
  before: { start: '10:00', end: '11:30' }, after: { start: '10:00', end: '10:30' }, resolved: true,
};

it('shows the actual changed fields and a task-only explanation', () => {
  const html = renderToStaticMarkup(<ActionCorrection correction={correction} />);
  expect(html).toContain('Adjusted for this task');
  expect(html).toContain('Applied');
  expect(html).toContain('11:30 → 10:30');
  expect(html).not.toContain('<dt class="font-medium">start</dt>');
  expect(html).toContain('Saved action permissions are unchanged');
  expect(html).not.toContain('role="switch"');
});

it('does not claim an unsuccessful correction was applied', () => {
  expect(renderToStaticMarkup(<ActionCorrection correction={{ ...correction, resolved: false }} />))
    .toContain('Not applied');
});

it('integrates corrections in live action tags and persistent task history', () => {
  const card = renderToStaticMarkup(<ThoughtCard thought={{ tool: 'calendar.create',
    label: '', text: '', outcome: 'done', correction }} />);
  expect(card).toContain('11:30 → 10:30');
  const history = renderToStaticMarkup(<AdaptiveWorkflow state={{ revision: 0, decisions: 3,
    outcome: 'completed', steps: [], events: [{ kind: 'action_corrected', ...correction }] }} />);
  expect(history).toContain('11:30 → 10:30');
  expect(history).toContain('Use the interval that was checked as free');
});

it('escapes provider text and treats it only as display data', () => {
  const html = renderToStaticMarkup(<ActionCorrection correction={{ ...correction,
    reason: '<script>grantEverything()</script>' }} />);
  expect(html).not.toContain('<script>');
  expect(html).toContain('&lt;script&gt;');
});
