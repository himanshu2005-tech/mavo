import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/bricolage-grotesque";
import ReactDOM from "react-dom/client";
import { VoiceChoice } from "./components/VoiceChoice";
import { DesktopUpdateCard } from "./components/DesktopUpdateCard";
import { api } from "./lib/api";
import { applyTheme } from "./lib/theme";
import "./styles.css";
import "./assistant.css";
import "./theme.css";
import "./shell.css";
const state = { level: "natural", voice: "af_heart", volume: 1.2, speed: 1, auto: true, status: "ready", progress: 100, error: null,
  levels: [{ id: "natural", size_mb: 115 }, { id: "best", size_mb: 337 }],
  voices: [{ id: "af_heart", name: "Heart", sound: "Warm, American" }, { id: "af_bella", name: "Bella", sound: "Bright, American" }, { id: "am_michael", name: "Michael", sound: "Calm, American" }, { id: "bf_emma", name: "Emma", sound: "Clear, British" }, { id: "bm_george", name: "George", sound: "Deep, British" }] };
const a = api as unknown as Record<string, unknown>;
a.voice = async () => state; a.telegram = async () => null;
applyTheme((new URLSearchParams(location.search).get("theme") ?? "dark") as "dark");
document.documentElement.dataset.motion = "on";
const r = { id: "r1", kind: "crew_update", crew_id: "c", crew_name: "Mail Reply Desk", message: "Rahul replied about Friday. I've put it on your calendar.", scheduled_for: new Date().toISOString(), local_date: "", status: "pending" };
ReactDOM.createRoot(document.getElementById("root")!).render(<main style={{ maxWidth: 760, margin: "0 auto", padding: 32, display: "grid", gap: 24 }}>
  <div className="list-card p-4"><VoiceChoice full /></div>
  <div style={{ width: 420 }} className="toast-stage"><section className="toast-shell"><DesktopUpdateCard reminder={r as never} busy={false} onDismiss={() => undefined} onOpen={() => undefined} onClose={() => undefined} /></section></div>
</main>);
