import { useEffect, useState } from "react";
import { api } from "../lib/api";

export function ChatRetention({ onChange }: { onChange?: () => void }) {
  const [hours, setHours] = useState<0 | 24 | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const load = () => api.chatRetention().then(v => { if (active) { setHours(v.hours); setError(""); } }).catch(() => { if (active) setError("Chat expiry could not load."); });
    void load();
    window.addEventListener("mavo-chat-retention", load);
    return () => { active = false; window.removeEventListener("mavo-chat-retention", load); };
  }, []);
  return <div className="chat-retention">
    <label><span className="sr-only">Disappearing messages for all chats</span><select aria-label="Disappearing messages for all chats" disabled={busy || hours === null}
      title="Completed chat messages disappear after 24 hours. Pending requests, work history and saved memory stay. Applies to all chats on this account."
      value={hours ?? "loading"} onChange={async e => {
        const next = Number(e.target.value) as 0 | 24;
        setBusy(true); setError("");
        try { const saved = await api.setChatRetention(next); setHours(saved.hours); onChange?.(); window.dispatchEvent(new Event("mavo-chat-retention")); }
        catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save chat expiry."); }
        finally { setBusy(false); }
      }}>{hours===null&&<option value="loading" disabled>Chat expiry</option>}<option value="24">Disappear after 24h</option><option value="0">Keep chat history</option></select></label>
    {error && <span role="alert">{error}</span>}
  </div>;
}
