import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ModalPortal } from './ModalPortal';

it('preserves server-renderable dialog contents without requiring a browser or changing actions', () => {
  let dismissed = false;
  const html = renderToStaticMarkup(<ModalPortal onDismiss={() => { dismissed = true; }}><section role="alertdialog" aria-label="Delete Crew?">Cancel first</section></ModalPortal>);
  expect(html).toContain('role="alertdialog"');
  expect(html).toContain('Cancel first');
  expect(dismissed).toBe(false);
});
