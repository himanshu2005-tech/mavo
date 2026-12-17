/* The Mavo desktop app, redrawn as illustrations. Every name, message and number here is made
   up; nothing is a screenshot of a real workspace. Layouts follow the real screens. */
import type { CSSProperties } from "react";
import { AppTop, Icon, Mark } from "./ui";

type Agent = { name: string; when: string; x: number; y: number; hue: string; state?: "needs" | "idle" | "listening" };
const AGENTS: Agent[] = [
  { name: "Inbox Summary", when: "Every day at 9:00", x: 68, y: 18, hue: "#f2a93b", state: "needs" },
  { name: "Paper Digest", when: "Mondays at 8:00", x: 40, y: 11, hue: "#b892ff" },
  { name: "Battery Watch", when: "Every hour", x: 75, y: 52, hue: "#5ec8f2", state: "idle" },
  { name: "Instant Mail Alert", when: "When mail arrives", x: 80, y: 36, hue: "#3ddc97", state: "listening" },
  { name: "Lunch Reminder", when: "Daily at 12:30", x: 56, y: 69, hue: "#3ddc97" },
  { name: "Repo Triage", when: "Every 2 hours", x: 22, y: 30, hue: "#ff7eb6" },
  { name: "Drive Space Watch", when: "Every hour", x: 25, y: 62, hue: "#3ddc97" },
  { name: "Standup Notes", when: "Weekdays at 10:00", x: 44, y: 84, hue: "#b892ff" },
];
const initials = (name: string) => name.split(" ").slice(0, 2).map(w => w[0]).join("");

/** Home: your agents around you, on a map. */
export function MapScreen() {
  const cx = 52, cy = 47;
  return <div className="m-app">
    <AppTop alert="Inbox Summary needs you" />
    <div className="m-map">
      <aside className="m-panel">
        <div className="m-panel-head"><Icon name="globe" /><b>Connections</b><span>11</span></div>
        <div className="m-group"><span>Model routes</span><em>2</em></div>
        <div className="m-row"><span className="m-ico c-blue"><Icon name="cloud" /></span><div><b>Cloud route</b><small>your own key</small></div><span className="m-pill">Cloud</span></div>
        <div className="m-row"><span className="m-ico c-pink"><Icon name="cpu" /></span><div><b>Ollama</b><small>qwen2.5:7b</small></div><span className="m-pill">Local</span></div>
        <div className="m-group"><span>Resources</span><em>4</em></div>
        <div className="m-row"><span className="m-ico c-green"><Icon name="feed" /></span><div><b>News feeds</b></div></div>
        <div className="m-row"><span className="m-ico c-red"><Icon name="mail" /></span><div><b>Gmail</b></div></div>
        <div className="m-row"><span className="m-ico c-amber"><Icon name="calendar" /></span><div><b>Calendar</b></div></div>
        <div className="m-row"><span className="m-ico c-violet"><Icon name="cpu" /></span><div><b>This computer</b></div></div>
        <div className="m-group"><span>Actions</span><em>5</em></div>
        <div className="m-row"><span className="m-ico c-amber"><Icon name="bell" /></span><div><b>Desktop alerts</b></div></div>
        <div className="m-row"><span className="m-ico c-violet"><Icon name="send" /></span><div><b>Send mail</b></div></div>
        <p className="m-panel-foot">Select a connection to see its agents.</p>
      </aside>
      <div className="m-canvas">
        <svg className="m-wires" viewBox="0 0 100 100" preserveAspectRatio="none">
          {AGENTS.map((a, i) => <path key={a.name} className={i % 3 === 0 ? "live" : ""} d={`M${cx} ${cy} C ${(cx + a.x) / 2} ${cy}, ${(cx + a.x) / 2} ${a.y}, ${a.x} ${a.y}`} style={{ stroke: a.hue }} />)}
        </svg>
        <span className="m-new"><Icon name="plus" size={13} />New agent</span>
        <div className="m-you" style={{ left: `${cx}%`, top: `${cy}%` }}><span>You</span><small>Memory</small></div>
        {AGENTS.map(a => <div key={a.name} className={`m-agent ${a.state ?? ""}`} style={{ left: `${a.x}%`, top: `${a.y}%`, "--hue": a.hue } as CSSProperties}>
          <span className="m-av">{initials(a.name)}</span>
          <div><b>{a.name}</b><small>{a.state === "needs" ? "Needs attention" : a.state === "listening" ? `Listening · ${a.when}` : a.state === "idle" ? "Waiting" : `Running · ${a.when}`}</small></div>
          <i />
        </div>)}
        <div className="m-tray">
          <div className="m-tray-head"><b>Mavo</b><span><i />8 running</span></div>
          <div className="m-tray-row">↗ Open Mavo</div>
          <div className="m-tray-row">Agents <em>8</em></div>
          <div className="m-tray-row warn"><b>Inbox Summary needs you</b><small>Should I archive the 4 newsletters it found?</small></div>
          <div className="m-tray-row">Mute <span className="m-seg"><span>5 min</span><span>15 min</span><span>1 h</span></span></div>
        </div>
      </div>
    </div>
  </div>;
}

/** Chat: describe a responsibility; Mavo Core proposes a Crew and you turn it on. */
export function ChatScreen() {
  return <div className="m-app">
    <AppTop />
    <div className="m-chat">
      <div className="m-thread">
        <div className="m-msg you">Every weekday at 9, tell me what I missed in my inbox and on my calendar. Nothing gets sent without me.</div>
        <div className="m-msg core"><span className="m-core-av"><Mark /></span><div>
          <p>Here's a Crew for that. It reads your mail and calendar, writes one short summary, and puts it on your desktop. It can't send or change anything.</p>
          <div className="m-setup">
            <div className="m-setup-head"><span className="m-av" style={{ "--hue": "#f2a93b" } as CSSProperties}>MC</span><div><b>Morning catch-up</b><small>Weekdays at 9:00 · 2 agents</small></div><span className="m-badge">New</span></div>
            <div className="m-setup-cols">
              <div><h5>Agents</h5>
                <p><b>Inbox reader</b> finds what needs you and skips newsletters.</p>
                <p><b>Day planner</b> lists today's events and any clashes.</p>
              </div>
              <div><h5>What it needs</h5>
                <p className="m-need"><span className="m-tag read">Read</span>Gmail: search and read</p>
                <p className="m-need"><span className="m-tag read">Read</span>Calendar: today's events</p>
                <p className="m-need"><span className="m-tag change">Changes</span>None</p>
                <p className="m-need"><span className="m-tag alert">Alert</span>Tell me on my desktop</p>
              </div>
            </div>
            <div className="m-critic"><Icon name="check" size={14} />Tested on made-up emails · Checked by a critic</div>
            <div className="m-setup-foot"><span className="m-btn primary">Turn it on</span><span className="m-btn">Change something</span></div>
          </div>
        </div></div>
      </div>
      <div className="m-composer"><span>Tell Mavo what you want looked after…</span><span className="m-send"><Icon name="send" size={15} /></span></div>
    </div>
  </div>;
}

type Card = { name: string; color: string; icon: string; state: "on" | "off" | "soon" | "qr"; who?: string; reads: string[]; changes: string[] };
const CARDS: Card[] = [
  { name: "Google", color: "#ea4335", icon: "mail", state: "on", who: "you@example.com", reads: ["Search mail", "Read calendar", "Read to-dos"], changes: ["Send mail", "Add events"] },
  { name: "Notion", color: "#e9e9e9", icon: "note", state: "on", who: "Personal workspace", reads: ["Search Notion", "Read a page", "Query a database"], changes: ["Create a page", "Comment"] },
  { name: "Slack", color: "#e01e5a", icon: "chat", state: "soon", reads: ["Search Slack", "Read a channel"], changes: ["Send a message", "React"] },
  { name: "GitHub", color: "#b892ff", icon: "repo", state: "off", reads: ["Your chosen repos"], changes: ["Open an issue", "Comment"] },
];

/** Connections: sign in on each app's own site; Mavo shows what agents could do with it. */
export function ConnectScreen() {
  return <div className="m-app">
    <AppTop />
    <div className="m-page">
      <div className="m-page-head"><h3>Connections</h3><p>Connecting an app lets you choose it for an agent. Nothing uses it until you allow it.</p></div>
      <div className="m-cards">
        {CARDS.map(c => <div key={c.name} className="m-card">
          <div className="m-card-head"><span className="m-ico" style={{ color: c.color }}><Icon name={c.icon} /></span><div><b>{c.name}</b><small>{c.state === "on" ? c.who : c.state === "soon" ? "Coming soon" : "Not connected"}</small></div>
            {c.state === "on" ? <span className="m-ok"><i />Connected</span> : c.state === "soon" ? <span className="m-pill">Soon</span> : <span className="m-btn small">Connect</span>}</div>
          <div className="m-acts">{c.reads.map(r => <span key={r}><span className="m-tag read">Read</span>{r}</span>)}{c.changes.map(r => <span key={r}><span className="m-tag change">Changes</span>{r}</span>)}</div>
        </div>)}
        <div className="m-card wide">
          <div className="m-card-head"><span className="m-ico" style={{ color: "#3ddc97" }}><Icon name="phone" /></span><div><b>WhatsApp</b><small>Linking… scan with your phone</small></div><span className="m-pill warn">Experimental</span></div>
          <div className="m-qr-row">
            <div className="m-qr" />
            <ol><li>Open WhatsApp on your phone</li><li>Settings → Linked devices → Link a device</li><li>Point your phone at this code</li></ol>
          </div>
          <p className="m-risk">WhatsApp doesn't officially support this. Use it for your own replies, never bulk messages.</p>
        </div>
      </div>
    </div>
  </div>;
}

type Rule = { label: string; what: string; kind: "read" | "change"; choice: 0 | 1 | 2 };
const RULES: Rule[] = [
  { label: "Find notes", what: "Search your notes by words and see matching lines.", kind: "read", choice: 2 },
  { label: "Read a note", what: "Read one note in full.", kind: "read", choice: 2 },
  { label: "Write a note", what: "Start a new note, or add to the end of one. Never replaces what's there.", kind: "change", choice: 1 },
];
const GROUPS = [["Mail", 9], ["Calendar", 4], ["Tasks", 4], ["Notes", 3], ["Files", 8], ["Browser", 15], ["WhatsApp", 2], ["Windows", 11], ["Terminal", 1]] as const;

/** Action rules: every action an agent could take, in plain words, and your default for it. */
export function RulesScreen() {
  return <div className="m-app">
    <AppTop />
    <div className="m-rules">
      <aside className="m-groups"><h4>Action rules</h4>{GROUPS.map(([g, n]) => <div key={g} className={g === "Notes" ? "on" : ""}><span>{g}</span><em>{n}</em></div>)}</aside>
      <div className="m-rules-main">
        <div className="m-page-head"><h3>Notes</h3><p>Plain-text and Markdown notes (.md, .txt) in folders you choose, like an Obsidian vault. For any other kind of file, see Files.</p></div>
        {RULES.map((r, i) => <div key={r.label} className={`m-rule ${i === 2 ? "open" : ""}`}>
          <span className={`m-tag ${r.kind}`}>{r.kind === "read" ? "Read" : "Changes"}</span>
          <div><b>{r.label}</b><small>{r.what}</small></div>
          <span className="m-seg">{["Off", "Ask first", "Allowed"].map((o, n) => <span key={o} className={n === r.choice ? "on" : ""}>{o}</span>)}</span>
        </div>)}
        <div className="m-crews"><h5>Each Crew <em>· 1 of 3 allowed</em></h5>
          <div><span className="m-av" style={{ "--hue": "#b892ff" } as CSSProperties}>SN</span><b>Standup Notes</b><span className="m-seg"><span>Off</span><span className="on">Ask first</span><span>Allowed</span></span></div>
          <div><span className="m-av" style={{ "--hue": "#f2a93b" } as CSSProperties}>MC</span><b>Morning catch-up</b><span className="m-seg"><span className="on">Off</span><span>Ask first</span><span>Allowed</span></span></div>
        </div>
      </div>
    </div>
  </div>;
}

/** What happened: each run, with the report it wrote and what it touched. */
export function ReportScreen() {
  const runs = [["9:00", "Morning catch-up", "Finished · 3 things need you", true], ["8:00", "Paper Digest", "Finished · 5 new papers", false], ["7:12", "Instant Mail Alert", "Woke on new mail · told you", false], ["Yesterday", "Drive Space Watch", "All fine · 212 GB free", false]] as const;
  return <div className="m-app">
    <AppTop />
    <div className="m-report">
      <aside className="m-runs"><h4>What happened</h4>{runs.map(([t, n, s, on]) => <div key={n} className={on ? "on" : ""}><em>{t}</em><b>{n}</b><small>{s}</small></div>)}</aside>
      <article className="m-doc">
        <span className="m-kicker">Morning catch-up · Tuesday</span>
        <h3>Three things need you today</h3>
        <ol>
          <li><b>Contract review from Priya</b> is due Thursday. She asked whether section 4 still works for you.</li>
          <li><b>Dentist at 14:30</b> overlaps the design review (14:00–15:00).</li>
          <li><b>Your flight on Friday</b>: check-in opens tonight at 19:00.</li>
        </ol>
        <p className="m-skipped">Skipped 11 newsletters and 4 receipts.</p>
        <div className="m-sources"><span>Read</span><i>Gmail · 18 messages</i><i>Calendar · 6 events</i><span>Changed</span><i>Nothing</i></div>
        <div className="m-setup-foot"><span className="m-btn primary">Reply to Priya…</span><span className="m-btn">Ask about this</span></div>
      </article>
    </div>
  </div>;
}

export const SCREENS = { map: MapScreen, chat: ChatScreen, connect: ConnectScreen, rules: RulesScreen, report: ReportScreen };
