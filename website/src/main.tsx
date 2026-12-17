import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import { currentPage, PAGES, Site } from "./App";

// Links from the old one-page site: /#privacy, /#download, /#terms.
const old: Record<string, string> = { "#privacy": "/privacy/", "#download": "/download/", "#inside": "/tour/" };
if (currentPage() === "home" && old[window.location.hash]) window.location.replace(old[window.location.hash]);

const page = currentPage();
document.title = PAGES[page].title;
createRoot(document.getElementById("root")!).render(<React.StrictMode><Site page={page} /></React.StrictMode>);
