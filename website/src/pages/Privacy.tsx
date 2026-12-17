import type { ReactNode } from "react";
import policy from "../content/privacy.md?raw";

function inline(text: string): ReactNode[] {
  return text.split(/(\[[^\]]+\]\(https:\/\/[^\s)]+\)|\*\*[^*]+\*\*)/g).map((part, i) => {
    const link = /^\[([^\]]+)\]\((https:\/\/[^\s)]+)\)$/.exec(part);
    if (link) return <a key={i} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    return part;
  });
}
export function Privacy() {
  return <main id="main" className="policy-page content"><a className="back-link" href="/">← Back to Mavo</a>
    <div className="policy-intro"><span className="eyebrow">YOUR INFORMATION</span><h1>Privacy, in plain sight.</h1><p>This download site has no analytics, advertising, account forms or connection to your local Mavo workspace. The hosting provider can process network and access information. GitHub handles downloads under its own policies.</p><p>The desktop app’s full privacy notice is below. You can also <a href="/privacy.md">read the Markdown document</a>.</p></div>
    <article className="policy-document">{policy.trim().split(/\r?\n\s*\r?\n/).map((block, i) => {
      const text = block.replace(/\r?\n(?!- )/g, " ");
      if (block.startsWith("# ")) return <h2 key={i}>{block.slice(2).trim()}</h2>;
      if (block.startsWith("## ")) return <h3 key={i}>{block.slice(3).trim()}</h3>;
      if (block.startsWith("- ")) return <ul key={i}>{block.split(/\r?\n- /).map((row, n) => <li key={n}>{inline(row.replace(/^- /, "").replace(/\r?\n/g, " "))}</li>)}</ul>;
      return <p key={i}>{inline(text)}</p>;
    })}</article>
  </main>;
}
