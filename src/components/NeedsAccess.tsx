import { Bell, KeyRound, LoaderCircle, Settings2, Zap } from "lucide-react";
import { Switch } from "./CrewSetupCard";
import { useState } from "react";
import { api } from "../lib/api";
import { useGoogleConnection } from "../lib/useGoogleConnection";
import { useAppStore } from "../store/app";
import type { CrewInstance, GoogleCapability, GoogleStatus } from "../types";
import { permissionLabels } from "./PermissionPicker";
import { plainAccess } from "../lib/plainAccess";

const GOOGLE_SERVICES = new Set(["gmail", "calendar", "tasks", "drive", "contacts", "youtube"]);

/** One switch: a thing the agent asked for, in plain words. Sending mail is one switch even
 *  though it is two codes (Google's gmail:send and Mavo's gmail.send action). */
export interface Grant { key: string; label: string; caps: GoogleCapability[]; ops: string[] }

/** The Google access an action runs on: sending mail needs gmail:send, other mail changes
 *  gmail:modify, anything else that changes a Google service its :write. */
function googleGrant(op: string): GoogleCapability | null {
  const [service, verb] = op.split(".");
  if (!GOOGLE_SERVICES.has(service)) return null;
  return `${service}:${verb === "send" ? "send" : service === "gmail" ? "modify" : "write"}` as GoogleCapability;
}

/** What an added agent still waits on, from its setup's own list: each thing it asked for as
 *  one switch, its desktop alerts, a Google connection, and anything only its settings can
 *  hold (limits to review). */
export function accessNeeds(crew: Pick<CrewInstance, "configuration_plan">) {
  const missing = (crew.configuration_plan as { missing?: string[] } | undefined)?.missing ?? [];
  const grants = new Map<string, Grant>();
  const other: string[] = [];
  let alerts = false, connect = false;
  const grant = (key: string, label: string) => grants.get(key) ?? grants.set(key, { key, label, caps: [], ops: [] }).get(key)!;
  for (const item of [...new Set(missing)]) {
    const code = item.startsWith("Allow ") ? item.slice(6) : "";
    if (code in permissionLabels) {
      const g = grant(code, plainAccess(code));
      if (!g.caps.includes(code as GoogleCapability)) g.caps.push(code as GoogleCapability);
    } else if (/^[a-z_]+\.[a-z_.]+$/.test(code)) {
      const cap = googleGrant(code);
      const g = grant(cap ?? code, plainAccess(cap ?? code));
      g.ops.push(code);
      if (cap && !g.caps.includes(cap)) g.caps.push(cap);
    } else if (item === "Allow desktop updates") alerts = true;
    else if (item === "Connect the required Google services") connect = true;
    else other.push(item);
  }
  return { grants: [...grants.values()], alerts, connect, other };
}

/** Whether the room shows the card: it waits on setup, or Google ended its sign-in. */
export function needsAccess(crew: CrewInstance, google: GoogleStatus | null): boolean {
  return crew.runtime_state === "needs_setup" || !!google?.expired;
}

function GoogleMark() {
  return <svg viewBox="0 0 18 18" width="15" height="15" aria-hidden="true">
    <path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.62z" />
    <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.8.54-1.84.86-3.04.86-2.34 0-4.32-1.58-5.03-3.7H.96v2.33A9 9 0 0 0 9 18z" />
    <path fill="#FBBC05" d="M3.97 10.72A5.41 5.41 0 0 1 3.68 9c0-.6.1-1.18.29-1.72V4.95H.96A9 9 0 0 0 0 9c0 1.45.35 2.83.96 4.05l3.01-2.33z" />
    <path fill="#EA4335" d="M9 3.58c1.32 0 2.5.45 3.44 1.35l2.58-2.58A9 9 0 0 0 .96 4.95l3.01 2.33C4.68 5.16 6.66 3.58 9 3.58z" />
  </svg>;
}

/** In an agent's room, what it needs before it can work: a switch for each thing it asked for
 *  (reading, sending, booking, its alerts), all on, and one button that gives what is on.
 *  "Connect Google" first when Google is not connected for them, "Reconnect" when Google
 *  ended the sign-in. Only limits to review still go to its settings. */
export function NeedsAccess({ crew, onSettings, google: given }: { crew: CrewInstance; onSettings: () => void; google?: ReturnType<typeof useGoogleConnection> }) {
  const own = useGoogleConnection(!given);
  const google = given ?? own;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [off, setOff] = useState<Set<string>>(new Set());
  // Ask me first, per action that cannot be undone: as its setup chose, until switched here.
  const chosen0 = ((crew.configuration_plan as { draft?: { requested_actions?: { operation: string; ask?: boolean | null }[] } } | undefined)?.draft?.requested_actions ?? []);
  const [asks, setAsks] = useState<Record<string, boolean>>(() => Object.fromEntries(chosen0.filter(a => a.ask != null).map(a => [a.operation, !!a.ask])));
  const { grants, alerts, connect, other } = accessNeeds(crew);
  const status = google.status;
  const expired = !!status?.expired;
  const have = new Set(status?.capabilities ?? []);
  const chosen = grants.filter(g => !off.has(g.key));
  const alertsOn = alerts && !off.has("alerts");
  const caps = [...new Set(chosen.flatMap(g => g.caps))];
  const notConnected = caps.filter(c => !have.has(c));
  const needsGoogle = expired || notConnected.length > 0 || (connect && !!status && !status.signed_in);
  const something = grants.length > 0 || alerts;
  const canAllow = !needsGoogle && (something || connect);
  const flip = (key: string, on: boolean) => setOff(prev => { const next = new Set(prev); if (on) next.delete(key); else next.add(key); return next; });

  async function allow() {
    setBusy(true); setError(null);
    try { useAppStore.getState().upsertCrew(await api.allowCrew(crew.id, { capabilities: caps, actions: chosen.flatMap(g => g.ops), ask: asks, notifications: alertsOn })); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not allow it."); }
    finally { setBusy(false); }
  }
  // Reconnecting asks again for everything it had, so no agent loses what it was given.
  const reconnect = () => void google.connect({ capabilities: [...new Set([...(status?.capabilities ?? []), ...caps])] as GoogleCapability[] });

  const title = expired ? "Google access expired" : needsGoogle ? "It needs Google access" : "It needs your OK";
  const line = expired ? "Google ended the sign-in. Reconnect, and it carries on." : needsGoogle ? "Connect Google, then allow it." : "Switch on what it may do.";
  return <section className="needs-access" aria-label={title}>
    <div className="na-head"><span className="na-icon">{needsGoogle ? <GoogleMark /> : <KeyRound size={15} />}</span>
      <div><b>{title}</b><p>{line}</p></div></div>
    {something && <ul className="na-list na-switches">
      {grants.map(g => <li key={g.key} data-off={off.has(g.key) || undefined}>
        {g.caps.length ? <GoogleMark /> : <Zap size={14} />}<span>{g.label}</span>
        <Switch on={!off.has(g.key)} disabled={busy} onChange={on => flip(g.key, on)} /></li>).flatMap((row, n) => {
        const g = grants[n];
        const asked = g.ops.filter(op => op in asks);
        return asked.length && !off.has(g.key) ? [row, <li key={g.key + ":ask"} data-sub="" data-off={!asked.every(op => asks[op]) || undefined}>
          <span>Ask me first · {g.label}</span><Switch on={asked.every(op => asks[op])} disabled={busy} onChange={on => setAsks(prev => ({ ...prev, ...Object.fromEntries(asked.map(op => [op, on])) }))} /></li>] : [row];
      })}
      {alerts && <li data-off={off.has("alerts") || undefined}><Bell size={14} /><span>Send you alerts</span>
        <Switch on={!off.has("alerts")} disabled={busy} onChange={on => flip("alerts", on)} /></li>}
    </ul>}
    {google.pending ? <div className="na-actions"><p className="na-wait"><LoaderCircle size={13} className="animate-spin" />Finish in your browser…</p>
      <button type="button" className="btn-quiet" onClick={() => void google.cancel()}>Cancel</button></div>
    : <div className="na-actions">
      {needsGoogle && <button type="button" className="btn-google" disabled={google.busy} onClick={expired ? reconnect : () => void google.connect({ capabilities: notConnected.length ? notConnected : caps })}>
        <GoogleMark />{expired ? "Reconnect Google" : "Connect Google"}</button>}
      {canAllow && <button type="button" className="btn-primary" disabled={busy} onClick={() => void allow()}>
        {busy && <LoaderCircle size={13} className="animate-spin" />}{something ? "Allow" : "Carry on"}</button>}
      {other.length > 0 && <button type="button" className="btn-quiet" onClick={onSettings}><Settings2 size={13} />Limits</button>}
    </div>}
    {(error || google.error) && <p className="na-error" role="alert">{error || google.error}</p>}
  </section>;
}
