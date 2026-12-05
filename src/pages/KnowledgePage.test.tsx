import {renderToStaticMarkup} from 'react-dom/server';
import {expect,it} from 'vitest';
import {KnowledgePage} from './KnowledgePage';

it('makes direct fact entry discoverable without using a model or a hidden icon', () => {
  const html = renderToStaticMarkup(<KnowledgePage/>);
  expect(html).toContain('Add something Mavo should know');
  expect(html).toContain('aria-label="Save fact"');
  expect(html).toMatch(/<form[^>]*class="kn-add"/);
  expect(html).toContain('My hobbies are cricket');
  expect(html).not.toContain('role="status"');
});
