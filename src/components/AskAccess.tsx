import { Check, KeyRound, LoaderCircle } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { groupedAccess, plainAccess } from "../lib/plainAccess";
import { useGoogleConnection } from "../lib/useGoogleConnection";
import type { CrewAsk } from "../types";

/** An agent asked, in its room, to read something it can't yet ("I'd need to read your Gmail
 *  to find that. Allow it?"). Allow gives it just that, kept from now on, and it answers. When
 *  Google isn't connected for it yet, it opens Google's sign-in first. */
export function AskAccess({ crewId, item, onAnswered }: { crewId: string; item: CrewAsk; onAnswered: (run: CrewAsk) => void }) {
  const google = useGoogleConnection(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function allow() {
    setBusy(true); setError(null);
    try {
      const result = await api.allowAsk(crewId, item.id);
      if ("connect" in result) {
        await google.connect({ capabilities: result.connect });
        setNote("Finish connecting Google in your browser, then press Allow again.");
        return;
      }
      setNote(null);
      onAnswered(result);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not allow it."); }
    finally { setBusy(false); }
  }
  return <div className="ask-a ask-access">
    <p>{item.answer}</p>
    {!!item.needs?.length && <ul className="ask-needs">{groupedAccess(item.needs).map(n => <li key={n}><KeyRound size={12} aria-hidden="true" />{plainAccess(n)}</li>)}</ul>}
    {item.allowed ? <p className="ask-allowed"><Check size={13} aria-hidden="true" />Allowed</p>
      : <div className="ask-access-actions">
        <button type="button" className="btn-primary" disabled={busy || google.busy} onClick={() => void allow()}>
          {busy && <LoaderCircle size={13} className="animate-spin" />}Allow</button>
        <span>Only reading. You can turn it off in its settings.</span>
      </div>}
    {note && <p className="ask-access-note">{note}</p>}
    {(error || google.error) && <p className="ask-failed" role="alert">{error ?? google.error}</p>}
  </div>;
}
