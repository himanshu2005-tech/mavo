import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/bricolage-grotesque";
import ReactDOM from "react-dom/client";
import { WorkplaceChoice } from "./components/WorkplaceChoice";
import { api } from "./lib/api";
import { applyTheme } from "./lib/theme";
import "./styles.css";
import "./onboarding.css";
import "./assistant.css";
import "./finish.css";
import "./theme.css";
import "./shell.css";
const a = api as unknown as Record<string, unknown>;
a.workplace = async () => ({ folder: null, suggested: "C:\\Users\\you\\Documents\\Mavo" });
applyTheme((new URLSearchParams(location.search).get("theme") ?? "dark") as "dark");
document.documentElement.dataset.motion = "on";
ReactDOM.createRoot(document.getElementById("root")!).render(<main className="onboarding" style={{ padding: 48 }}><div className="ob-column" style={{ maxWidth: 560 }}>
  <p className="ob-eyebrow">Step 5 of 5</p><h1>Where Mavo works</h1><p className="ob-line">One folder on this computer where Mavo does its work. It never works outside it.</p>
  <div className="ob-body"><WorkplaceChoice onChange={() => undefined} /></div></div></main>);
