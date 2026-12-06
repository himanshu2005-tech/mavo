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
import "./styles.css";
import "./glass.css";
import "./assistant.css";  // the setup look, everywhere
import "./finish.css";  // minimal, and motion that never slides across
import "./swiss.css";  // the Swiss look, when it is the chosen style
import "./map-style.css";  // the map, set on top of whichever look
import "./rooms-style.css";  // the rooms view, to match the map
import "./chat-style.css";  // the chat, as a written exchange
import "./overlay-style.css";  // the desktop overlay, in the app's theme and style
import "./mcp-connectors.css";  // Notion, Slack (MCP) on Connect
import "./action-rules.css";  // Actions: the default and each Crew for one action

startTheme();
startMotionPreferences();
startMaterialPreferences();

const overlay = new URLSearchParams(window.location.search).get("overlay");
if(overlay) document.documentElement.classList.add("overlay-root");
const Root = overlay === "reminder" ? ReminderOverlay : overlay === "status" ? StatusOverlay : App;
ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><ThemeProvider><MotionProvider><ErrorBoundary compact={overlay === "status"}><Root /></ErrorBoundary></MotionProvider></ThemeProvider></React.StrictMode>);
