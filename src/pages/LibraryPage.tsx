import { EmptyNote } from "../components/EmptyNote";
import { Search } from "lucide-react";
import { useMemo, useState } from "react";
import { AgentBot, paletteStyle } from "../components/AgentBot";
import { PageHeader } from "../components/PageHeader";
import { CATEGORIES, LIBRARY, findAgents } from "../lib/library";
import { useAppStore } from "../store/app";

/** Ready-made agents. "Use" puts the request in the chat; setup and a test still come first. */
export function LibraryPage() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<string | null>(null);
  const shown = useMemo(() => findAgents(query, category), [query, category]);
  const kinds = useMemo(() => Object.keys(CATEGORIES).filter(c => LIBRARY.some(a => a.category === c)), []);
  return <>
    <PageHeader eyebrow="Library" title="Crew library" description="Choose a responsibility. Review its sources, access and first-run check in chat." />
    <div className="page-content">
      <div className="library-tools">
        <label className="library-search"><Search size={13} aria-hidden="true" /><input aria-label="Search the library" placeholder="Search" value={query} onChange={e => setQuery(e.target.value)} /></label>
        <div className="library-kinds" role="tablist" aria-label="Kinds">
          <button role="tab" aria-selected={category === null} onClick={() => setCategory(null)}>All</button>
          {kinds.map(c => <button key={c} role="tab" aria-selected={category === c} onClick={() => setCategory(c)}>{CATEGORIES[c]}</button>)}
        </div>
      </div>
      {!shown.length && <EmptyNote word="Nope, nothing." info="The Library holds ready-made agents. Pick one, check it in chat, and turn it on; or ask Mavo for one that fits you exactly." />}
      <ul className="library-list bento-grid" aria-label="Ready-made agents">{shown.map(agent => <li key={agent.name}>
        <span className="library-bot" style={paletteStyle(agent.category)} aria-hidden="true"><AgentBot seed={agent.name} state="ready" /></span>
        <div className="min-w-0 flex-1">
          <p>{agent.name}</p>
          <span>{agent.goal}</span>
          <small>{CATEGORIES[agent.category] ?? agent.category} · {agent.when}{agent.uses.length ? ` · ${agent.uses.join(", ")}` : ""}</small>
          <details className="library-blueprint"><summary>Workflow & safeguards</summary>
            <ol>{agent.blueprint.stages.map(stage => <li key={stage}>{stage}</li>)}</ol>
            <p><strong>Needs</strong>{agent.requirements}</p>
            <p><strong>Checks</strong>{agent.blueprint.verify}</p>
            <p><strong>If blocked</strong>{agent.blueprint.recover}</p>
            <p className="library-access-note">Suggested connections are not grants. Nothing runs until setup is complete.</p>
          </details>
        </div>
        <button className="btn-secondary" aria-label={`Use ${agent.name}`} onClick={() => useAppStore.getState().startInChat(agent.prompt)}>Use</button>
      </li>)}</ul>
    </div>
  </>;
}
