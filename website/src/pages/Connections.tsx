import { useState } from "react";
import { APPS, LOCAL, type App } from "../data";
import { Arrow, Icon } from "../ui";

function AppCard({ app }: { app: App }) {
  return <article className="app-card" id={app.id}>
    <header><span className="app-ico" style={{ color: app.color }}><Icon name={app.icon} size={20} /></span><div><h3>{app.name}</h3><small>{app.connect}</small></div>{app.tag && <span className={`chip ${app.tag === "Experimental" ? "warn" : ""}`}>{app.tag}</span>}</header>
    {app.reads.length > 0 && <div className="acts"><h4><span className="tag read">Read</span>Looks, never changes</h4><dl>{app.reads.map(([l, w]) => <div key={l}><dt>{l}</dt><dd>{w}</dd></div>)}</dl></div>}
    {app.changes.length > 0 && <div className="acts"><h4><span className="tag change">Changes</span>Asks you first, unless you allow it</h4><dl>{app.changes.map(([l, w]) => <div key={l}><dt>{l}</dt><dd>{w}</dd></div>)}</dl></div>}
  </article>;
}

const TABS = [["apps", "Your apps", APPS], ["local", "On this computer", LOCAL]] as const;

export function Connections() {
  const [tab, setTab] = useState<"apps" | "local">("apps");
  const list = TABS.find(t => t[0] === tab)![2];
  return <main id="main">
    <section className="content page-head">
      <span className="eyebrow">What it can do</span>
      <h1>Every action, <em>in one sentence.</em></h1>
      <p>This is the full list of what Mavo’s agents can read and change. <b>Read</b> only looks. <b>Changes</b> asks you first, unless you allow that exact action for that agent.</p>
      <div className="legend"><span><span className="tag read">Read</span>Looks, never changes anything</span><span><span className="tag change">Changes</span>Sends, edits, moves or deletes</span></div>
    </section>
    <section className="content">
      <div className="seg-tabs" role="tablist" aria-label="Where the actions happen">{TABS.map(([id, label, items]) =>
        <button key={id} role="tab" aria-selected={tab === id} aria-controls="app-list" onClick={() => setTab(id)}>{label}<em>{items.length}</em></button>)}</div>
      <div className="app-grid" id="app-list" role="tabpanel">{list.map(app => <AppCard key={app.id} app={app} />)}</div>
      <aside className="note-box"><h2>Notes, Files or Projects?</h2>
        <p><b>Notes</b> are your plain-text and Markdown notes (.md, .txt) in a folder you choose, like an Obsidian vault. <b>Files</b> is any file in folders you allow. <b>Projects</b> are folders Mavo makes for things it builds for you.</p>
        <a className="text-link" href="/tour/#rules">See it in Action rules <Arrow /></a>
      </aside>
    </section>
  </main>;
}
