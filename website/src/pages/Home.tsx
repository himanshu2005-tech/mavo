import { STEPS, TERMS } from "../data";
import { ChatScreen, MapScreen, RulesScreen, ReportScreen } from "../screens";
import { AppWindow, Arrow } from "../ui";

export function Terms() {
  return <section className="section content" aria-labelledby="terms-title">
    <div className="section-head"><span className="eyebrow">How it’s put together</span><h2 id="terms-title">Five words, <em>and you know Mavo.</em></h2></div>
    <dl className="terms">{TERMS.map(([term, short, body]) => <div key={term}><dt>{term}</dt><dd><b>{short}</b> {body}</dd></div>)}</dl>
  </section>;
}

const PEEKS = [
  { id: "chat", title: "Ask for it", body: "Describe what you want looked after. Mavo proposes a Crew.", Screen: ChatScreen },
  { id: "rules", title: "Decide what it may do", body: "Every action in plain words. Off, ask first, or allowed.", Screen: RulesScreen },
  { id: "report", title: "Read what it did", body: "Each run leaves a report: what it read, what it changed.", Screen: ReportScreen },
];

export function Home() {
  return <main id="main">
    <section className="hero content">
      <span className="eyebrow">A personal AI workspace for Windows</span>
      <h1>Agents that look after <em>the small stuff,</em> while you get on with your day.</h1>
      <div className="hero-row">
        <p>Tell Mavo what you want kept on top of. It builds a small Crew of agents, shows you exactly what they’ll read and change, and runs them on your computer, with your models.</p>
        <div className="hero-actions"><a className="button primary" href="/tour/">Take the tour <Arrow /></a><a className="button ghost" href="/download/">Get Mavo for Windows</a></div>
      </div>
    </section>
    <div className="hero-shot content"><AppWindow caption="Your agents around you. Each one runs on a schedule or when something happens; amber means it needs you."><MapScreen /></AppWindow></div>

    <section className="section content" aria-labelledby="peek-title">
      <div className="section-head"><span className="eyebrow">Before you install</span><h2 id="peek-title">See every screen <em>first.</em></h2><p>The tour walks through the app as it really looks, step by step, with made-up data.</p></div>
      <div className="peeks">{PEEKS.map(({ id, title, body, Screen }) => <a key={id} className="peek" href={`/tour/#${id}`}>
        <div className="peek-shot"><AppWindow caption={title}><Screen /></AppWindow></div>
        <h3>{title} <Arrow /></h3><p>{body}</p>
      </a>)}</div>
    </section>

    <section className="section content" aria-labelledby="how-title">
      <div className="section-head"><span className="eyebrow">How it works</span><h2 id="how-title">You describe it. <em>You approve it.</em></h2></div>
      <div className="how-grid">{STEPS.map(([n, title, body]) => <article key={n}><span className="step-number">{n}</span><h3>{title}</h3><p>{body}</p></article>)}</div>
    </section>

    <Terms />

    <div className="band"><section className="section content principles" aria-labelledby="principles-title">
      <div><span className="eyebrow">Local first</span><h2 id="principles-title">On your computer. <em>Not a black box.</em></h2><a href="/privacy/" className="text-link">Read the privacy policy <Arrow /></a></div>
      <div className="principle-list">
        <article><h3>Your workspace stays here.</h3><p>Conversations, Crews and reports are stored on this PC. Sign-ins are encrypted to your Windows account.</p></article>
        <article><h3>You choose what leaves it.</h3><p>Run a local model through Ollama, or bring your own cloud key. Connected apps only see what an allowed action needs.</p></article>
        <article><h3>Changes ask first.</h3><p>Reading, changing and each app are permissions of their own, per agent. Nothing is allowed until you press Turn it on.</p></article>
      </div>
    </section></div>

    <section className="section content cta" aria-labelledby="cta-title">
      <h2 id="cta-title">Ready when <em>you are.</em></h2>
      <div className="hero-actions"><a className="button primary" href="/download/">Get Mavo for Windows <Arrow /></a><a className="button ghost" href="/connections/">See what it can do</a></div>
    </section>
  </main>;
}
