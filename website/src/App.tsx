import type { ReactNode } from "react";
import { REPOSITORY } from "./release";
import { Arrow, Mark } from "./ui";
import { Home } from "./pages/Home";
import { Tour } from "./pages/Tour";
import { Connections } from "./pages/Connections";
import { DownloadPage } from "./pages/Download";
import { Privacy } from "./pages/Privacy";
import "./styles.css";
import "./screens.css";

export type Page = "home" | "tour" | "connections" | "download" | "privacy";
export const PAGES: Record<Page, { path: string; label: string; title: string; render: () => ReactNode }> = {
  home: { path: "/", label: "Home", title: "Mavo · A little more in sync", render: () => <Home /> },
  tour: { path: "/tour/", label: "Tour", title: "Tour · Mavo", render: () => <Tour /> },
  connections: { path: "/connections/", label: "What it can do", title: "What it can do · Mavo", render: () => <Connections /> },
  privacy: { path: "/privacy/", label: "Privacy", title: "Privacy · Mavo", render: () => <Privacy /> },
  download: { path: "/download/", label: "Download", title: "Download · Mavo", render: () => <DownloadPage /> },
};
const NAV: Page[] = ["tour", "connections", "privacy"];

export function Site({ page }: { page: Page }) {
  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <div className="site-header-bar"><header className="site-header content">
      <a href="/" className="brand" aria-label="Mavo home"><span><Mark /></span>Mavo</a>
      <nav aria-label="Main navigation">
        {NAV.map(id => <a key={id} href={PAGES[id].path} aria-current={id === page ? "page" : undefined}>{PAGES[id].label}</a>)}
        <a className="nav-download" href="/download/" aria-current={page === "download" ? "page" : undefined}>Get Mavo <Arrow /></a>
      </nav>
    </header></div>
    {PAGES[page].render()}
    <div className="site-footer-bar"><footer className="site-footer content">
      <div className="footer-brand"><a className="brand" href="/"><span><Mark /></span>Mavo</a><p>A little more space for being human.</p></div>
      <nav aria-label="Footer">
        <div><h2>Mavo</h2><a href="/tour/">Tour</a><a href="/connections/">What it can do</a><a href="/download/">Download</a></div>
        <div><h2>Trust</h2><a href="/privacy/">Privacy</a><a href="/privacy.md">Privacy (Markdown)</a></div>
        <div><h2>Elsewhere</h2><a href={REPOSITORY} target="_blank" rel="noopener noreferrer">GitHub ↗</a><a href="mailto:hello.mavodev@gmail.com">Say hello ↗</a></div>
      </nav>
      <small>© 2026 Mavo · Developer preview · Illustrations show made-up data, not real workspaces.</small>
    </footer></div>
  </>;
}

/** The page named on <body data-page>. Old one-page links (#privacy, #download) still land. */
export function currentPage(): Page {
  const named = document.body.dataset.page as Page | undefined;
  return named && named in PAGES ? named : "home";
}
