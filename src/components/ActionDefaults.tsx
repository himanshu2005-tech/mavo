import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { ActionRule } from "./ActionAccessEditor";

type Group = { key: string; label: string; hint?: string; ops: string[]; needs: "google" | null };

/** The kinds of actions, as a person thinks of them: one switch each. */
export const GROUPS: Group[] = [
  { key: "send", label: "Send email", ops: ["gmail.send", "gmail.draft"], needs: "google" },
  { key: "calendar", label: "Add and change calendar events", ops: ["calendar.create", "calendar.update", "calendar.delete", "calendar.invite"], needs: "google" },
  { key: "tasks", label: "Add and change tasks", ops: ["tasks.create", "tasks.update", "tasks.complete", "tasks.delete"], needs: "google" },
  { key: "tidy", label: "Tidy your inbox", hint: "Archive, mark read, star, move to trash", ops: ["gmail.archive", "gmail.mark_read", "gmail.mark_unread", "gmail.star", "gmail.unstar", "gmail.to_inbox", "gmail.trash"], needs: "google" },
  { key: "browse", label: "Open and read websites", ops: ["browser.open", "browser.navigate", "browser.read", "browser.search", "browser.scroll", "browser.wait", "browser.close"], needs: null },
  { key: "click", label: "Click and type on websites", hint: "Never passwords", ops: ["browser.click", "browser.double_click", "browser.hover", "browser.fill", "browser.select", "browser.press", "browser.drag", "browser.upload"], needs: null },
];

type Policy = { operation: string; available: boolean; rule: ActionRule };

/** Which of a group's actions exist here, and whether all of them are allowed. */
export function groupState(group: Group, policies: Policy[]): { ops: Policy[]; on: boolean } {
  const ops = policies.filter(p => group.ops.includes(p.operation) && p.available !== false);
  return { ops, on: ops.length > 0 && ops.every(p => p.rule.enabled) };
}

/** What Mavo may do, chosen once in setup (and kept by Start over's backup): the person's own
 *  switches, saved as Mavo's action settings, so they are not set again action by action in
 *  Settings. New agents still ask for their own on their setup card. */
export function ActionDefaults({ connectedOnly = false, initial }: { connectedOnly?: boolean; initial?: { policies: Policy[]; connected: string[] } }) {
  const [policies, setPolicies] = useState<Policy[] | null>(initial?.policies ?? null);
  const [connected, setConnected] = useState<Set<string> | null>(initial ? new Set(initial.connected) : connectedOnly ? null : new Set(["google"]));
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (initial) return;
    void api.actionPolicies(undefined, true).then(v => setPolicies(v.actions)).catch(() => setError("Couldn't load these."));
  }, [initial]);
  useEffect(() => {
    if (initial || !connectedOnly) return;
    void api.connectors().then(list => setConnected(new Set(list.filter(c => c.connected).map(c => c.provider)))).catch(() => setConnected(new Set()));
  }, [connectedOnly, initial]);
  async function choose(group: Group, on: boolean) {
    if (!policies) return;
    const { ops } = groupState(group, policies);
    setBusy(group.key); setError(null);
    try {
      for (const p of ops) {
        const rule: ActionRule = { ...p.rule, enabled: on, mode: on ? "unrestricted" : p.rule.mode };
        await api.saveActionPolicy(p.operation, rule);
      }
      setPolicies((await api.actionPolicies(undefined, true)).actions);
    } catch { setError("Couldn't save that. Try again."); }
    finally { setBusy(null); }
  }
  if (!policies || !connected) return error ? <p className="action-asks-note" role="alert">{error}</p> : null;
  const rows = GROUPS.filter(g => (!g.needs || connected.has(g.needs)) && groupState(g, policies).ops.length);
  if (!rows.length) return null;
  return <section className="action-asks action-defaults" aria-label="What Mavo may do">
    <h3>What Mavo may do</h3>
    {rows.map(group => {
      const { on } = groupState(group, policies);
      return <div key={group.key} className="action-asks-row">
        <span>{group.label}{group.hint && <small>{group.hint}</small>}</span>
        <button type="button" role="switch" aria-checked={on} aria-label={group.label} className="resource-switch" disabled={busy !== null} onClick={() => void choose(group, !on)}><span /></button>
      </div>;
    })}
    <p className="action-asks-note">This is what Mavo itself may do when you ask it in chat. Each new agent still asks for its own on its setup card. Change any of it later in Settings → Actions.</p>
    {error && <p className="action-asks-note" role="alert">{error}</p>}
  </section>;
}
