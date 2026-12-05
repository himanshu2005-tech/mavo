import { LoaderCircle } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { MavoMark } from './MavoMark';
import { GlassBackdrop } from './GlassBackdrop';
import { initialSessionState, SessionStartup, SESSION_POLL_MS, SESSION_STARTUP_RETRY_MS } from '../lib/sessionStartup';

export function SessionGate({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState(initialSessionState);
  useEffect(() => {
    let active = true, fetching = false;
    let timer: number | undefined;
    const startup = new SessionStartup();
    async function refresh() {
      if (fetching) return; fetching = true;
      window.clearTimeout(timer);
      let delay = SESSION_POLL_MS;
      try {
        const status = await api.session();
        if (active) {
          const next = startup.success(status);
          setConnection(next);
        }
      } catch (reason) {
        if (active) {
          const next = startup.failure(reason);
          setConnection(next);
          if (next.phase === 'checking') delay = SESSION_STARTUP_RETRY_MS;
        }
      } finally {
        fetching = false;
        if (active) timer = window.setTimeout(() => void refresh(), delay);
      }
    }
    const retry = () => { if (!fetching) { startup.retry(); setConnection(initialSessionState()); void refresh(); } };
    void refresh();
    window.addEventListener("mavo-session-changed", refresh);
    window.addEventListener('mavo-session-retry', retry);
    return () => { active = false; window.clearTimeout(timer); window.removeEventListener("mavo-session-changed", refresh); window.removeEventListener('mavo-session-retry', retry); };
  }, []);
  // No account needed: once Mavo's local service answers, the workspace opens. Signing in is
  // only for Mavo Core, optional, in Settings.
  if (connection.phase === 'ready') return children;
  // Starting: only the mark and a loader. Words only when something is wrong.
  if (connection.phase === 'checking') return <div className="startup-screen startup-quiet"><MavoMark size={30} label="Mavo"/><LoaderCircle size={18} className="animate-spin startup-loader" role="status" aria-label="Starting Mavo"/></div>;
  return <div className="startup-screen grid min-h-screen place-items-center bg-ink p-8"><GlassBackdrop/><div className="startup-card w-full max-w-lg"><div className="mb-7 text-center"><span className="mx-auto mb-4 grid place-items-center"><MavoMark size={30}/></span></div>
    <div><p role="alert" className="notice error-notice">{connection.error}</p><button className="btn-secondary mt-3" onClick={() => window.dispatchEvent(new Event('mavo-session-retry'))}>Retry connection</button></div>
  </div></div>;
}
