import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

const controls = 'button:not(:disabled),input:not(:disabled):not([type=hidden]),select:not(:disabled),textarea:not(:disabled),a[href],summary,[tabindex]:not([tabindex="-1"])';
const topmost = (node: Element) => node === [...document.querySelectorAll('.modal-layer')].at(-1);
const fieldsIn = (node: Element) => [...node.querySelectorAll<HTMLElement>(controls)]
  .filter(field => field.tabIndex >= 0 && field.getClientRects().length > 0);

/** Window-level dialogs must not live inside a filtered, transformed or scrolling pane.
 * Keep existing content/handlers; centralize placement, nested focus and Escape behavior. */
export function ModalPortal({ children, onDismiss }: { children: ReactNode; onDismiss?: () => void }) {
  const layer = useRef<HTMLDivElement>(null);
  const previous = useRef(typeof document === 'undefined' ? null : document.activeElement);
  useLayoutEffect(() => {
    const node = layer.current;
    if (!node) return;
    const focusInside = () => {
      const first = fieldsIn(node)[0];
      if (first) { first.focus(); return; }
      const dialog = node.querySelector<HTMLElement>('[role=dialog],[role=alertdialog]') ?? node;
      if (!dialog.hasAttribute('tabindex')) dialog.tabIndex = -1;
      dialog.focus();
    };
    const keepInside = (event: FocusEvent) => {
      if (!topmost(node) || !(event.target instanceof Element) || node.contains(event.target)) return;
      // These are legitimate top-layer readers or portaled pickers opened by modal content.
      if (event.target.closest('dialog[open],.mavo-options,.set-all-menu')) return;
      focusInside();
    };
    if (!node.contains(document.activeElement)) focusInside();
    document.addEventListener('focusin', keepInside);
    const trigger = previous.current;
    return () => { document.removeEventListener('focusin', keepInside); if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus(); };
  }, []);
  if (typeof document === 'undefined') return <>{children}</>;
  return createPortal(<div ref={layer} className="modal-layer" onClick={event => event.stopPropagation()} onKeyDown={event => {
    if (event.defaultPrevented || !layer.current || !topmost(layer.current)) return;
    // Native top-layer readers and their own Escape/focus handling win over their parent.
    if (event.target instanceof Element && event.target.closest('dialog[open]')) return;
    // The action menu closes at document level; let it consume Escape before its page.
    if (event.key === 'Escape' && document.querySelector('.set-all-menu')) return;
    if (event.target instanceof Element && event.target.closest('.mavo-options,.set-all-menu')) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onDismiss?.(); }
    if (event.key !== 'Tab') return;
    const fields = fieldsIn(layer.current);
    const first = fields[0], last = fields.at(-1);
    if (!first || !last) { event.preventDefault(); return; }
    const outside = !layer.current?.contains(document.activeElement);
    if (event.shiftKey && (outside || document.activeElement === first)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && (outside || document.activeElement === last)) { event.preventDefault(); first.focus(); }
  }}>{children}</div>, document.body);
}
