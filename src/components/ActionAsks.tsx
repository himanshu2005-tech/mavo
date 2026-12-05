import { useEffect, useState } from "react";
import { api, type ActionAsks as Asks } from "../lib/api";

const ROWS: { key: keyof Asks; label: string; needs: "google" | "github" }[] = [
  { key: "send", label: "Sending email", needs: "google" },
  { key: "calendar", label: "Events and tasks", needs: "google" },
  { key: "github", label: "GitHub", needs: "github" },
];

/** When agents ask you first: one plain choice per kind of action, saved as soon as it is
 *  picked. New agents follow it; deleting anything always asks. In setup (connectedOnly) it asks
 *  only about the accounts just connected: asked before connecting, it was about accounts the
 *  person did not have in Mavo yet. */
export function ActionAsks({ connectedOnly = false }: { connectedOnly?: boolean }) {
  const [asks, setAsks] = useState<Asks | null>(null);
  const [connected, setConnected] = useState<Set<string> | null>(connectedOnly ? null : new Set(["google", "github"]));
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { void api.actionAsks().then(setAsks).catch(() => setError("Couldn't load these.")); }, []);
  useEffect(() => {
    if (!connectedOnly) return;
    void api.connectors()
      .then(list => setConnected(new Set(list.filter(c => c.connected).map(c => c.provider))))
      .catch(() => setConnected(new Set()));
  }, [connectedOnly]);
  async function choose(key: keyof Asks, ask: boolean) {
    if (!asks) return;
    const before = asks;
    setAsks({ ...asks, [key]: ask });
    try { setAsks(await api.saveActionAsks({ [key]: ask })); setError(null); }
    catch { setAsks(before); setError("Couldn't save that. Try again."); }
  }
  if (!asks || !connected) return error ? <p className="action-asks-note" role="alert">{error}</p> : null;
  const rows = ROWS.filter(row => connected.has(row.needs));
  if (!rows.length) return <p className="action-asks-note">Nothing to set yet: you didn't connect Google or GitHub. You can connect them later in Resources, and set this in Settings.</p>;
  return <section className="action-asks" aria-label="When agents act">
    {!connectedOnly && <h3>When agents act</h3>}
    {rows.map(row => <div key={row.key} className="action-asks-row">
      <span>{row.label}</span>
      <div className="segmented" role="group" aria-label={row.label}>
        <button type="button" aria-pressed={asks[row.key]} onClick={() => void choose(row.key, true)}>Ask me first</button>
        <button type="button" aria-pressed={!asks[row.key]} onClick={() => void choose(row.key, false)}>Just do it</button>
      </div>
    </div>)}
    <p className="action-asks-note">Deleting always asks first. You can change this later in Settings.</p>
    {error && <p className="action-asks-note" role="alert">{error}</p>}
  </section>;
}
