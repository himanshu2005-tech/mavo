import { useState } from "react";
import { FAQ } from "../data";
import manifest from "../release.json";
import { fileSize, REPOSITORY, windowsRelease } from "../release";
import { Arrow, Mark } from "../ui";

export function Download({ release = windowsRelease(manifest) }: { release?: ReturnType<typeof windowsRelease> }) {
  const [copied, setCopied] = useState<"ready" | "done" | "failed">("ready");
  async function copy() { try { await navigator.clipboard.writeText(release!.sha256); setCopied("done"); } catch { setCopied("failed"); } }
  return <div className="download-card">
    <div className="download-heading"><span className="download-mark"><Mark /></span><div><h2>Mavo for Windows</h2><span>{release ? `Version ${release.version} · ${fileSize(release.sizeBytes)}` : "Developer preview"}</span></div></div>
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
  </div>;
}

export function DownloadPage() {
  return <main id="main">
    <section className="content download-section">
      <div>
        <span className="eyebrow">Download</span>
        <h1>A small app. <em>A little more headspace.</em></h1>
        <p>Windows first. Local by default. Not sure yet? <a className="inline-link" href="/tour/">Take the tour</a> first.</p>
        <ul className="requirements">
          <li>Windows 10 or 11, 64-bit</li>
          <li>A local model through Ollama, or your own cloud AI key</li>
          <li>Your PC awake while your Crews work in the background</li>
          <li>Node.js 20+, only if you link WhatsApp</li>
        </ul>
      </div>
      <Download />
    </section>
    <section className="section content faq-section" aria-labelledby="faq-title">
      <div><span className="eyebrow">Good questions</span><h2 id="faq-title">Before you start</h2></div>
      <div>{FAQ.map(([question, answer]) => <details key={question}><summary>{question}<span aria-hidden="true">+</span></summary><p>{answer}</p></details>)}</div>
    </section>
  </main>;
}
