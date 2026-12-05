import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { ShieldCheck, X } from "lucide-react";
import policy from "../../PRIVACY.md?raw";
import { Report } from "./Report";

function keepReaderFocus(event: KeyboardEvent<HTMLDialogElement>) {
  if (event.key !== "Tab") return;
  const modal = event.currentTarget;
  const stops = [...modal.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], [tabindex="0"]')].filter(node => node.getClientRects().length);
  const first = stops[0], last = stops.at(-1);
  if (!first || !last) return;
  if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
    event.preventDefault(); last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
    event.preventDefault(); first.focus();
  }
}

/** One canonical, bundled notice: readable offline without an account or API request. */
export function PrivacyPolicyContent() {
  return <article className="privacy-content"><Report text={policy} truncate={false} /></article>;
}

export function PrivacyPolicyLink() {
  const [open, setOpen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement;
    const modal = dialog.current;
    modal?.showModal();
    return () => { modal?.close(); if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); };
  }, [open]);
  return <>
    <button type="button" className="privacy-link" onClick={() => setOpen(true)}>Privacy policy</button>
    {open && createPortal(<dialog ref={dialog} className="privacy-dialog" aria-labelledby={title} onKeyDown={keepReaderFocus} onCancel={() => setOpen(false)} onClose={() => setOpen(false)}>
      <header><h2 id={title}>Privacy policy</h2><button type="button" autoFocus className="btn-quiet" aria-label="Close privacy policy" onClick={() => setOpen(false)}><X size={17} /></button></header>
      <div className="privacy-scroll" tabIndex={0} aria-label="Privacy policy document"><PrivacyPolicyContent /></div>
      <footer>Reading this does not change your permissions.</footer>
    </dialog>, document.body)}
  </>;
}

export function PrivacyPolicyCard() {
  return <section className="list-card" aria-label="Privacy"><div className="list-row">
    <ShieldCheck size={19} className="text-zinc-400 shrink-0" aria-hidden="true" />
    <div className="min-w-0 flex-1"><h2 className="text-sm font-medium">Privacy</h2><p className="text-xs text-zinc-500">Local storage, cloud processing and your choices.</p></div>
    <PrivacyPolicyLink />
  </div></section>;
}
