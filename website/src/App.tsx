import { useEffect, useState, type KeyboardEvent } from "react";
import manifest from "./release.json";
import { fileSize, REPOSITORY, windowsRelease } from "./release";
import { Privacy } from "./Privacy";
import "./styles.css";

function Arrow({ down = false }: { down?: boolean }) {
  return <svg className={down ? "arrow down" : "arrow"} viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4 10h12m-5-5 5 5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}
function Mark() {
  // The Mavo symbol: a solid, square-cut M, and above it one small block for the Core its
  // agents report to (Mavo's violet). The same symbol as the desktop app.
  return <svg viewBox="0 0 32 32" aria-hidden="true"><path fill="currentColor" d="M4 28V9h6.5L16 17.5 21.5 9H28v19h-5.5V18.5L16 27l-6.5-8.5V28z" /><path className="mark-core" d="M13 3h6v5h-6z" /></svg>;
}

const EXAMPLES = [
  { tab: "My day", title: "A little less juggling.", request: "Keep my day organized, and help me catch what matters.", nodes: ["Inbox curator", "Day planner", "Task keeper"], sources: ["Mail", "Calendar", "Tasks"] },
  { tab: "Stay curious", title: "Keep your curiosity going.", request: "Watch the topics I care about. Bring me the useful parts.", nodes: ["Source scout", "News reader", "Research partner"], sources: ["Public feeds", "Browser", "Notes"] },
  { tab: "Everyday things", title: "Less to keep in your head.", request: "Remind me about the small things, and keep an eye on my PC.", nodes: ["Meal reminders", "Storage watch", "Battery check"], sources: ["Schedule", "Storage", "Battery"] },
];

export function WorkspacePreview() {
  const [selected, select] = useState(0);
  const example = EXAMPLES[selected];
  function onKey(event: KeyboardEvent) {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? EXAMPLES.length - 1 : (selected + (event.key === "ArrowRight" ? 1 : EXAMPLES.length - 1)) % EXAMPLES.length;
    select(next);
    document.getElementById(`example-tab-${next}`)?.focus();
  }
  return <div className="workspace-preview" aria-label="Illustrative Mavo workspace">
    <div className="preview-title"><span className="window-dots" aria-hidden="true"><i /><i /><i /></span><span className="mini-brand"><Mark />Mavo</span><span>Your workspace</span></div>
    <div className="preview-tabs"><div role="tablist" aria-label="Explore example responsibilities">{EXAMPLES.map((item, i) =>
      <button key={item.tab} id={`example-tab-${i}`} role="tab" aria-selected={i === selected} aria-controls="workspace-example" tabIndex={i === selected ? 0 : -1} onClick={() => select(i)} onKeyDown={onKey}>{item.tab}</button>)}
    </div></div>
    <div className="workspace-scene" id="workspace-example" role="tabpanel" aria-labelledby={`example-tab-${selected}`}>
      <div className="scene-copy"><span className="eyebrow">A Crew for your life</span><h2>{example.title}</h2></div>
      <div className="agent-map">
        <svg className="map-wires" viewBox="0 0 620 260" preserveAspectRatio="none" aria-hidden="true"><path d="M310 96C310 150 110 130 110 186M310 96V186M310 96C310 150 510 130 510 186" /></svg>
        <div className="map-core"><Mark /><span>Mavo Core</span></div>
        {example.nodes.map((name, i) => <div key={name} className={`map-agent agent-${i}`}><span className="agent-glyph" aria-hidden="true">{["✳", "◈", "⌘"][i]}</span><b>{name}</b><small>{example.sources[i]}</small></div>)}
      </div>
      <div className="example-request"><span aria-hidden="true">↳</span><p>“{example.request}”</p></div>
    </div>
    <div className="preview-foot"><span>Illustration · not a live session</span><span>One workspace. Your rules.</span></div>
  </div>;
}

export function Download({ release = windowsRelease(manifest) }: { release?: ReturnType<typeof windowsRelease> }) {
  const [copied, setCopied] = useState<"ready" | "done" | "failed">("ready");
  async function copy() { try { await navigator.clipboard.writeText(release!.sha256); setCopied("done"); } catch { setCopied("failed"); } }
  return <section className="download-section section content" id="download" aria-labelledby="download-title">
    <div>
      <span className="eyebrow">Made for your desktop</span>
      <h2 id="download-title">A small app.<br />A little more headspace.</h2>
      <p>Windows first. Local by default. Ready to become part of your everyday.</p>
      <ul className="requirements">
        <li>Windows 10 or 11, 64-bit</li>
        <li>A local model through Ollama, or your own cloud AI key</li>
        <li>Your PC awake while your Crew works in the background</li>
      </ul>
    </div>
    <div className="download-card">
      <div className="download-mark"><Mark /></div>
      <div className="download-heading"><h3>Mavo for Windows</h3><span>{release ? `Version ${release.version} · ${fileSize(release.sizeBytes)}` : "Developer preview"}</span></div>
      {release ? <>
        <a className="button primary download-button" href={release.url}>Download for Windows <Arrow down /></a>
        <p className="download-meta">Windows 10/11 · 64-bit · Signed by {release.publisher}</p>
        <details className="checksum"><summary>Verify your download</summary><p>SHA-256 identifies these exact installer bytes. It does not replace Windows signature verification.</p><code>{release.sha256}</code><button onClick={() => void copy()}>{copied === "done" ? "Copied" : "Copy checksum"}</button><span role="status">{copied === "failed" ? "Copy unavailable. Select the checksum above." : copied === "done" ? "Checksum copied." : ""}</span></details>
        <ol className="install-steps"><li>Download the installer.</li><li>Open it and check the publisher shown by Windows.</li><li>Set up your model and choose your connections in Mavo.</li></ol>
      </> : <>
        <p className="release-notice">The public Windows installer hasn’t been published yet. We’ll link it here when a signed build is ready.</p>
        <a className="button primary download-button" href={`${REPOSITORY}/releases`} target="_blank" rel="noopener noreferrer">View release updates <Arrow /></a>
        <a className="source-link" href={`${REPOSITORY}#run-the-desktop-app`} target="_blank" rel="noopener noreferrer">Developer? Run the preview from source ↗</a>
      </>}
      <p className="download-note">Cloud models use your provider’s credits. Local models run through Ollama. Your PC needs to be awake for background work.</p>
    </div>
  </section>;
}

/** The words Mavo uses everywhere, in plain language: what each piece is and does. */
export const TERMS: [string, string, string][] = [
  ["Mavo Core", "The assistant you talk to.", "You chat with Mavo Core. When you describe something you want looked after, it plans the work: which agents are needed, what each one may use, and when they run. It answers your questions and keeps your Crews coordinated."],
  ["Agent", "A helper with one job.", "An Inbox curator, a Day planner, a Placement scout. Each agent has its own instructions and can use only the connections and actions you allow it."],
  ["Crew", "A team of agents for one responsibility.", "“Keep my day organized” might become a Crew of three agents. A Crew runs on a schedule or when something happens, and reports back to you."],
  ["Connections", "What agents may read or use.", "Your Google account, GitHub, a site you have signed in to in Mavo’s browser, or public sources. Connecting one does not give every agent access: you choose per agent, and changes that matter ask you first."],
  ["Models and keys", "The AI behind it all.", "Mavo runs on an AI model you choose: one on your own PC through Ollama, or a cloud model with your own API key. Mavo Core and your agents can each use a different model."],
];

export function Terms() {
  return <section className="section content" id="terms" aria-labelledby="terms-title">
    <div className="section-head"><div><span className="eyebrow">How Mavo is put together</span><h2 id="terms-title">Mavo Core, Crews and agents.</h2></div><p>Five words you will see everywhere in Mavo, and what each one means.</p></div>
    <dl className="terms">{TERMS.map(([term, short, body]) => <div key={term}><dt>{term}</dt><dd><b>{short}</b> {body}</dd></div>)}</dl>
  </section>;
}

const STEPS = [
  ["1", "Start with a sentence.", "“Help me plan my day.” Describe what you need. Mavo helps shape a Crew and asks for the details that matter."],
  ["2", "Give it just enough.", "Choose a model, connect useful resources, and decide what it can read or change. Connecting an account doesn’t grant every agent access."],
  ["3", "Keep the bigger picture.", "Set a schedule or a supported trigger. See the work, inspect its results, and stop or refine your Crew whenever you need."],
];
const FAQ = [
  ["Do I need a cloud AI subscription?", "No. Mavo supports local models through Ollama, plus bring-your-own-key cloud routes. Cloud API charges are separate from the desktop application."],
  ["Does it keep working when my computer is off?", "No. For this Windows release, Mavo must be running and your computer awake. Hosted background execution is not included."],
  ["Is this ready for everyone yet?", "Mavo is a developer preview. Public distribution still needs release testing, signing, configured publisher services and provider authorization review. The download card reflects actual release availability."],
];

export default function App() {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => { if (["#download", "#inside", "#terms"].includes(hash)) { const frame = requestAnimationFrame(() => document.getElementById(hash.slice(1))?.scrollIntoView()); return () => cancelAnimationFrame(frame); } }, [hash]);
  useEffect(() => { const changed = () => { setHash(window.location.hash); if (window.location.hash === "#privacy" || !window.location.hash) window.scrollTo({ top: 0 }); }; window.addEventListener("hashchange", changed); return () => window.removeEventListener("hashchange", changed); }, []);
  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <div className="site-header-bar"><header className="site-header content">
      <a href="#" className="brand" aria-label="Mavo home"><span><Mark /></span>Mavo</a>
      <nav aria-label="Main navigation"><a href="#terms">Meet Mavo</a><a href="#privacy">Privacy</a><a className="nav-download" href="#download">Get Mavo <Arrow down /></a></nav>
    </header></div>
    {hash === "#privacy" ? <Privacy /> : <main id="main">
      <section className="hero content">
        <div className="hero-label"><span className="eyebrow">Your personal AI workspace</span><span className="preview-label"><i />Windows preview</span></div>
        <div className="hero-copy">
          <h1>Your life.<br /><span>A little more</span> <b>in sync.</b></h1>
          <div className="hero-aside">
            <p>For the things you want to keep on top of. Meet Mavo: a home for AI agents that work with your day, not just your next message.</p>
            <div className="hero-actions"><a className="button primary" href="#download">Get Mavo for Windows <Arrow down /></a><a className="button secondary" href="#inside">How it works</a></div>
            <span className="hero-note">Your models. Your connections. Your say.</span>
          </div>
        </div>
        <WorkspacePreview />
      </section>

      <Terms />

      <section className="section content" id="inside" aria-labelledby="inside-title">
        <div className="section-head"><div><span className="eyebrow">Less managing. More living.</span><h2 id="inside-title">You describe the responsibility.</h2></div><p>Mavo helps put the pieces together: the agents, the connections they need, and when they run.</p></div>
        <div className="how-grid">{STEPS.map(([n, title, body]) => <article key={n}><span className="step-number">{n}</span><h3>{title}</h3><p>{body}</p></article>)}</div>
      </section>

      <div className="principles-wrap"><section className="principles section content" aria-labelledby="principles-title">
        <div className="principle-heading"><span className="eyebrow">A closer kind of computing</span><h2 id="principles-title">Local first.<br /><span>Not a black box.</span></h2><a href="#privacy" className="text-link">Read the privacy policy <Arrow /></a></div>
        <div className="principle-list">
          <article><span aria-hidden="true">↳</span><div><h3>A workspace on your computer.</h3><p>Your conversations, Crew and checkpoints are stored locally. Tokens are protected on Windows; the workspace database itself is not encrypted.</p></div></article>
          <article><span aria-hidden="true">◈</span><div><h3>You choose what leaves it.</h3><p>Use local Ollama models or your own cloud route. Cloud AI and connected services receive the data needed for the work you authorize.</p></div></article>
          <article><span aria-hidden="true">⌘</span><div><h3>Access you can inspect.</h3><p>Resources, action policies and agent permissions are separate. Mavo is powerful software, not a promise of perfect automation or zero risk.</p></div></article>
        </div>
      </section></div>

      <Download />

      <section className="faq-section section content" aria-labelledby="faq-title">
        <div><span className="eyebrow">A few good questions</span><h2 id="faq-title">Before you start</h2></div>
        <div>{FAQ.map(([question, answer]) => <details key={question}><summary>{question}<span aria-hidden="true">+</span></summary><p>{answer}</p></details>)}</div>
      </section>
    </main>}
    <div className="site-footer-bar"><footer className="site-footer content">
      <a className="brand" href="#"><span><Mark /></span>Mavo</a>
      <p>A little more space for being human.</p>
      <div><a href={REPOSITORY} target="_blank" rel="noopener noreferrer">GitHub ↗</a><a href="#privacy">Privacy</a><a href="mailto:hello.mavodev@gmail.com">Say hello ↗</a></div>
      <small>© 2026 Mavo · Developer preview</small>
    </footer></div>
  </>;
}
