import { useEffect, useRef, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { api } from "../lib/api";
import type { ConnectorStatus } from "../types";

const LOGO: Record<string, string> = { notion: "N", slack: "#", whatsapp: "W" };

/** Notion, Slack and other MCP connectors: sign in once in the browser (OAuth 2.0 with PKCE),
 *  then each agent asks for what it needs on its setup card. The actions each connector offers
 *  are listed with what they are: Read, or Changes (which ask first unless you allow them). */
export function McpConnectorCards({ initial }: { initial?: ConnectorStatus[] }) {
  const [items, setItems] = useState<ConnectorStatus[] | null>(initial ?? null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ids, setIds] = useState<Record<string, string>>({});
  const poll = useRef<number | undefined>(undefined);

  async function load() {
    try { setItems((await api.connectors()).filter(c => c.kind === "mcp" || c.kind === "whatsapp")); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't load connectors."); }
  }
  useEffect(() => { if (!initial) void load(); return () => window.clearInterval(poll.current); }, [initial]);
  // While a sign-in is open in the browser, check until it finishes.
  useEffect(() => {
    window.clearInterval(poll.current);
    if (items?.some(c => c.signing_in)) poll.current = window.setInterval(() => void load(), 1500);
    return () => window.clearInterval(poll.current);
  }, [items]);

  async function connect(key: string) {
    setBusy(key); setError(null);
    try { const status = key === "whatsapp" ? await api.connectWhatsApp() : await api.connectMcp(key); setItems(list => list?.map(c => c.provider === key ? status : c) ?? null); window.setTimeout(() => void load(), 1500); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't start the sign-in."); }
    finally { setBusy(null); }
  }
  async function saveClient(key: string) {
    setBusy(key); setError(null);
    try { const status = await api.setMcpClient(key, ids[key] ?? ""); setItems(list => list?.map(c => c.provider === key ? status : c) ?? null); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't save the client ID."); }
    finally { setBusy(null); }
  }
  async function disconnect(key: string) {
    setBusy(key); setError(null);
    try { await (key === "whatsapp" ? api.disconnectWhatsApp() : api.disconnectMcp(key)); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't disconnect."); }
    finally { setBusy(null); }
  }

  if (!items?.length) return error ? <p role="alert" className="notice error-notice">{error}</p> : null;
  return <div className="mcp-cards">
    {items.map(c => {
      const waiting = !!c.signing_in || busy === c.provider;
      // Not ready for everyone yet (Slack, until Mavo's app is approved): a quiet row, its own-app
      // option tucked away; no error, no developer form in front of the person.
      const wa = c.kind === "whatsapp";
      const soon = !wa && !c.configured && !c.connected;
      return <article key={c.provider} className="list-card mcp-card" data-connected={c.connected || undefined} data-soon={soon || undefined} aria-label={c.name}>
        <header className="mcp-head">
          <span className="mcp-logo" aria-hidden="true">{LOGO[c.provider] ?? c.name[0]}</span>
          <div className="min-w-0 flex-1">
            <h3>{c.name}</h3>
            <p>{c.connected ? `Connected${c.email ? ` · ${c.email}` : ""}${wa && !c.online ? " · reconnecting…" : ""}` : c.description}</p>
          </div>
          {soon ? <span className="mcp-soon">Coming soon</span>
            : c.connected
            ? <button type="button" className="btn-quiet" disabled={waiting} onClick={() => void disconnect(c.provider)}>Disconnect</button>
            : <button type="button" className="btn-primary" disabled={waiting || !c.configured} onClick={() => void connect(c.provider)}>
                {waiting ? <><LoaderCircle size={13} className="animate-spin" aria-hidden="true" />{wa ? (c.qr ? "Waiting for your phone…" : "Starting…") : c.signing_in ? "Finish in your browser…" : "Opening…"}</> : `Connect ${c.name}`}</button>}
        </header>
        {wa && c.qr && !c.connected && <div className="mcp-qr">
          <img src={c.qr} alt="WhatsApp QR code to scan with your phone" width={176} height={176} />
          <ol>
            <li>Open WhatsApp on your phone.</li>
            <li>Tap <b>Settings</b> (iPhone) or <b>⋮</b> (Android), then <b>Linked devices</b>.</li>
            <li>Tap <b>Link a device</b> and point the phone at this code.</li>
          </ol>
        </div>}
        {wa && !c.configured && c.setup_needed && <p className="mcp-error" role="alert">{c.setup_needed}</p>}
        {c.error && !c.connected && !soon && !(wa && c.qr) && <p className="mcp-error" role="alert">{c.error}</p>}
        {/* What it can do, in two quiet lists: what it only reads, and what it changes. Each
            action's one-line description is on hover; Action rules shows it in full. */}
        {!soon && !!c.actions?.length && <div className="mcp-actions" aria-label={`${c.name} actions`}>
          {([["Reads", c.actions.filter(a => a.read_only)], ["Changes", c.actions.filter(a => !a.read_only)]] as const).map(([heading, list]) => list.length > 0 && <div className="mcp-col" key={heading}>
            <p className="mcp-col-head">{heading}<span>{list.length}</span></p>
            <ul>{list.map(a => <li key={a.operation} data-off={(c.connected && !a.available) || undefined}
              title={c.connected && !a.available ? `${c.name} doesn't offer this to your account` : a.description}>{a.label}</li>)}</ul>
          </div>)}
        </div>}
        {!c.connected && !soon && !wa && <p className="mcp-note">Signs in with {c.name} in your browser (OAuth). Mavo never sees your password. {c.needs}</p>}
        {wa && !c.connected && c.risk && <p className="mcp-note mcp-risk">Links this computer like WhatsApp Web. {c.risk}</p>}
        {c.takes_client_id && <details className="mcp-advanced">
          <summary>{c.own_client_id ? `Using your own ${c.name} app` : `Use your own ${c.name} app`}</summary>
          <p className="mcp-note">For companies with their own {c.name} app: paste its Client ID. See "Connecting apps" in Mavo's guide for the steps.</p>
          <form className="mcp-client" onSubmit={e => { e.preventDefault(); void saveClient(c.provider); }}>
            <input className="form-control" aria-label={`${c.name} app client ID`} placeholder="Client ID" value={ids[c.provider] ?? ""} onChange={e => setIds(v => ({ ...v, [c.provider]: e.target.value }))} />
            <button type="submit" className="btn-secondary" disabled={busy === c.provider}>Save</button>
          </form>
        </details>}
      </article>;
    })}
    {error && <p role="alert" className="notice error-notice">{error}</p>}
  </div>;
}
