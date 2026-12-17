import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { ReminderOverlay } from "./pages/ReminderOverlay";
import { StatusOverlay } from "./pages/StatusOverlay";
import { startTheme } from "./lib/theme";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { MotionProvider } from "./components/MotionProvider";
import { ThemeProvider } from "./components/ThemeProvider";
import { startMotionPreferences } from "./lib/motionPreferences";
import { startMaterialPreferences } from "./lib/materialPreferences";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/bricolage-grotesque";
import "./styles.css";
import "./assistant.css";
import "./finish.css";
import "./map-style.css";
import "./overlay-style.css";  // the desktop overlay, in the app's theme
import "./mcp-connectors.css";  // Notion, Slack, WhatsApp on Connections
import "./action-rules.css";  // Action rules: the default and each Crew for one action
// Selects and the model list, the Agents map, the chat history popup (glass.css carried
// these in; the app no longer loads glass.css itself).
import "./dropdowns.css";
import "./map-workspace.css";
import "./chat-simplicity.css";
import "./setup-card.css";  // the agent setup card, after the older styles
import "./constellation.css";  // Mavo and its agents, as a graph
import "./theme.css";  // the one look: last, so its tokens hold everywhere
import "./shell.css";  // the window: sidebar, pages, agents, chat
import "./bento.css";  // bento tiles, minimal: the shape every page shares, last of all
import "./orb.css";  // the desktop icon: a quiet tile, one small light

startTheme();
startMotionPreferences();
startMaterialPreferences();

const overlay = new URLSearchParams(window.location.search).get("overlay");
if(overlay) document.documentElement.classList.add("overlay-root");
const Root = overlay === "reminder" ? ReminderOverlay : overlay === "status" ? StatusOverlay : App;
ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><ThemeProvider><MotionProvider><ErrorBoundary compact={overlay === "status"}><Root /></ErrorBoundary></MotionProvider></ThemeProvider></React.StrictMode>);
