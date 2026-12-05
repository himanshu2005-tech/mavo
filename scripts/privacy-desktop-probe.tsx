// Browser-only fixtures. No user account, backend connection or saved settings.
import React from "react";
import { createRoot, type Root } from "react-dom/client";
import { PrivacyPolicyLink } from "../src/components/PrivacyPolicy";
import { OrbMenu } from "../src/pages/StatusOverlay";
import { MavoMark } from '../src/components/MavoMark';

let root: Root | null = null;
function prepare(overlay: boolean) {
  document.documentElement.classList.toggle("overlay-root", overlay);
  document.documentElement.style.minWidth = "0";
  document.body.style.minWidth = "0";
  const host = document.getElementById("root")!;
  host.style.minWidth = "0";
  root ??= createRoot(host);
  return root;
}

export function mountPrivacy() {
  prepare(false).render(<main style={{ padding: 20 }}><PrivacyPolicyLink /></main>);
}

export function mountMenu() {
  const nothing = () => undefined;
  prepare(true).render(<div className="orb-menu-stage"><OrbMenu headline="3 working" tone="busy" running={3} missed={12} pending={2}
    needs={[{ id: "fixture", name: "Long agent name that should stay inside the status menu", reason: "Waiting for a fixture answer; no real agent is running." }]} muted={false} confirmQuit={false}
    onOpen={nothing} onAgents={nothing} onMissed={nothing} onAttention={nothing} onNeed={nothing} onMute={nothing} onUnmute={nothing} onAskQuit={nothing} onQuit={nothing} />
    <div className="orb-foot"><span /><div className="orb-slot"><button className="status-orb" aria-label="Fixture Mavo icon"><MavoMark className="orb-mark"/></button></div></div></div>);
}
