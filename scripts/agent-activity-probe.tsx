// Isolated browser fixture: real sidebar components, no accounts, backend or model calls.
import React from "react";
import { createRoot, type Root } from "react-dom/client";
import { RoomMap } from "../src/components/RoomMap";
import { RunHistoryList, type PastRun } from "../src/components/RunHistory";
import { ToolCatalog, ToolTagList } from "../src/components/ToolCatalog";
import { api } from "../src/lib/api";
import type { CrewInstance } from "../src/types";

let root: Root | null = null;

/** UI-only HTTP boundary stub in this isolated test page, never in the app bundle. */
export function mountCatalog() {
  api.toolTags = async () => ({ tags: [
    { id: "find_free_times", label: "Find free calendar time", kind: "code", description: "Checks actual busy events.", uses_model: false, available: false, blocked: "Connect Calendar with read access." },
    { id: "summarise", label: "Summarise", kind: "think", description: "Uses the selected route.", uses_model: true, available: true, blocked: null },
  ] });
  root!.render(<main style={{ maxWidth: 450, padding: 20 }}><ToolCatalog crewId="isolated-fixture" /></main>);
}

export function mountActivity(crew: CrewInstance, runs: PastRun[]) {
  let host = document.getElementById("activity-probe");
  if (!host) {
    host = document.createElement("div"); host.id = "activity-probe";
    host.style.cssText = "position:fixed;inset:0;z-index:99999;background:var(--bg);";
    document.body.append(host); root = createRoot(host);
  }
  root!.render(<div className="rooms" style={{ height: "100%" }}>
    <nav className="rooms-rail" aria-label="Fixture agent list"><div className="room-row"><span className="room-row-text"><b>Mavo</b><span>Visual test only</span></span></div></nav>
    <main className="rooms-main"><div className="room-swap"><section className="room" style={{ height: "100%" }}>
      <header className="room-head"><div><h2>{crew.name}</h2><p className="room-sub">Isolated visual fixture · no live agent</p></div></header>
      <div className="room-body"><div className="room-chat"><div className="ask"><div className="ask-thread"><p>Messages stay in the conversation. Current work and past results have their own space.</p></div><div className="ask-box">Message this agent…</div></div></div>
        <RoomMap key={crew.id} crew={crew}>
          <section className="tool-catalog" aria-label="Fixture tool catalog"><div className="tool-catalog-content"><ToolTagList tags={[
            { id: "find_free_times", label: "Find free calendar time", kind: "code", description: "Uses the calendar's actual busy events and configured working hours.", uses_model: false, available: false, blocked: "Connect Calendar and grant read access before using this helper." },
            { id: "tasks.complete", label: "Complete task", kind: "action", description: "Runs only under saved action permissions.", uses_model: false, available: true, blocked: null },
            { id: "summarise", label: "Summarise", kind: "think", description: "Uses your selected AI route.", uses_model: true, available: true, blocked: null },
          ]}/></div></section>
          {runs.length > 0 && <div className="room-past"><RunHistoryList runs={runs} all /></div>}
        </RoomMap>
      </div>
    </section></div></main>
  </div>);
}
