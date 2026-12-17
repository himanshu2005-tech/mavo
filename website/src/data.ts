/** The words Mavo uses everywhere, in plain language: what each piece is and does. */
export const TERMS: [string, string, string][] = [
  ["Mavo Core", "The assistant you talk to.", "You chat with Mavo Core. When you describe something you want looked after, it plans the work: which agents are needed, what each one may use, and when they run."],
  ["Agent", "A helper with one job.", "An Inbox reader, a Day planner, a Battery watch. Each agent has its own instructions and can use only the connections and actions you allow it."],
  ["Crew", "A team of agents for one responsibility.", "“Keep my day organized” might become a Crew of three agents. A Crew runs on a schedule or when something happens, and reports back to you."],
  ["Connections", "What agents may read or use.", "Your Google account, Notion, GitHub, a site you signed in to in Mavo’s browser, or public sources. Connecting one doesn’t give every agent access: you choose per agent."],
  ["Models and keys", "The AI behind it all.", "A model on your own PC through Ollama, or a cloud model with your own API key. Mavo Core and each agent can use a different one."],
];

export const STEPS: [string, string, string][] = [
  ["01", "Say it in a sentence.", "“Every weekday at 9, tell me what I missed.” Mavo Core asks for the details that matter and proposes a Crew."],
  ["02", "See exactly what it needs.", "Before anything runs you see each agent, what it will read, what it may change, and when it runs. Then you press Turn it on."],
  ["03", "Check in when you like.", "Reports land in What happened. Anything that changes something asks you first, unless you’ve said it doesn’t need to."],
];

export const FAQ: [string, string][] = [
  ["Do I need a cloud AI subscription?", "No. Mavo runs local models through Ollama, or a cloud model with your own key. Cloud API charges are separate from Mavo."],
  ["Does it work when my computer is off?", "No. Mavo has to be running and your computer awake. There’s no hosted background service."],
  ["Can an agent send email or delete files on its own?", "Only if you allow that exact action for that agent. Out of the box, every change asks you first, and deleting files always asks."],
  ["Is it ready for everyone?", "Mavo is a developer preview. The download page shows whether a signed installer is available yet."],
];

export type Act = [label: string, what: string];
export type App = { id: string; name: string; tag?: string; connect: string; color: string; icon: string; reads: Act[]; changes: Act[] };

/** Every app and part of the computer an agent can use, and every action, in one sentence each.
 *  Mirrors the desktop app's own explanations (backend/src/mavo/action_help.py). */
export const APPS: App[] = [
  { id: "gmail", name: "Gmail", connect: "Connect Google", color: "#ea4335", icon: "mail",
    reads: [["Search mail", "Find emails by sender, subject, date or words."], ["Read an email or thread", "Read one message or a whole conversation."]],
    changes: [["Send", "Send a new email, or reply in a thread, from your Gmail."], ["Draft", "Write an email and leave it in Drafts for you to send."], ["Archive", "Take an email out of the inbox; it stays in All Mail."], ["Mark read / unread", "Change whether an email stands out."], ["Star / unstar", "Star an email, or remove its star."], ["Move to inbox", "Bring an archived email back to the inbox."], ["Trash", "Move an email to Trash (Gmail deletes it after 30 days)."]] },
  { id: "calendar", name: "Google Calendar", connect: "Connect Google", color: "#f2a93b", icon: "calendar",
    reads: [["Find events", "See events on a day or in a range, on any of your calendars."]],
    changes: [["Add an event", "Add an event to your calendar, just for you."], ["Invite people", "Add an event and email invitations to the people on it."], ["Change an event", "Change an event’s time, title or details."], ["Remove an event", "Remove an event from your calendar."]] },
  { id: "tasks", name: "Google Tasks", connect: "Connect Google", color: "#5ec8f2", icon: "check",
    reads: [["Find to-dos", "See to-dos by list, due date or status."]],
    changes: [["Add a to-do", "Add a to-do to Google Tasks."], ["Change a to-do", "Change a to-do’s title, notes or due date."], ["Complete", "Tick a to-do off as done."], ["Remove", "Remove a to-do."]] },
  { id: "notion", name: "Notion", connect: "Connect Notion", color: "#e9e9e9", icon: "note",
    reads: [["Search", "Find pages and databases by words."], ["Read a page", "Read a page or database."], ["Query a database", "Read rows of a database, filtered."], ["Read comments", "Read the comments and discussions on a page."], ["Find people", "Look up people in your workspace, to mention or assign them."]],
    changes: [["Create a page", "Add a page, or a database row."], ["Edit a page", "Change a page’s content or properties."], ["Comment", "Add a comment to a page."], ["Move a page", "Move pages under another page or database."], ["Duplicate a page", "Make a copy of a page."], ["Create a database", "Make a new database (a table of pages)."]] },
  { id: "slack", name: "Slack", tag: "Coming soon", connect: "Connect Slack", color: "#e01e5a", icon: "chat",
    reads: [["Search", "Find messages by words, people or channels."], ["Read a channel or thread", "Read the latest messages, or a thread’s replies."], ["Your channels", "The channels and chats you’re in, and who is in them."], ["Find people", "Find someone by name, and read their profile."], ["Read files and canvases", "Read a file someone shared, or a canvas."]],
    changes: [["Send a message", "Post to a channel, person or thread, as you."], ["Draft a message", "Leave a draft in Slack for you to send yourself."], ["Schedule a message", "Send a message later, at a set time."], ["React", "Add an emoji reaction."], ["Write a canvas", "Create a canvas, or change one."]] },
  { id: "whatsapp", name: "WhatsApp", tag: "Experimental", connect: "Scan a QR code", color: "#3ddc97", icon: "phone",
    reads: [["Read messages", "Read messages you received since WhatsApp was connected."], ["Wake on a message", "An agent can run when a message arrives, like it can for email."]],
    changes: [["Send a message", "Send a text to a person or group, as you."]] },
  { id: "github", name: "GitHub", connect: "Connect GitHub", color: "#b892ff", icon: "repo",
    reads: [["Read issues and pull requests", "Only in the repositories you chose."]],
    changes: [["Open an issue", "Open a new issue in one of your chosen repositories."], ["Comment", "Comment on an issue or pull request."]] },
];

export const LOCAL: App[] = [
  { id: "notes", name: "Notes", connect: "Choose a folder", color: "#f2a93b", icon: "note",
    reads: [["Find notes", "Search your notes by words and see matching lines."], ["Read a note", "Read one note in full."]],
    changes: [["Write a note", "Start a new note, or add to the end of one. Never replaces what’s there."]] },
  { id: "files", name: "Files", connect: "Choose folders", color: "#5ec8f2", icon: "folder",
    reads: [["List a folder", "See what’s in a folder."], ["Read a document", "Text, PDF, Word and similar."], ["Find files", "By name or by words inside them."]],
    changes: [["Move or rename", "Never replaces a file that’s already there."], ["Copy", "Never replaces a file that’s already there."], ["Back up", "Save a folder as a .zip."], ["Write", "Make a new file, or add to the end of one."], ["Delete", "Moves files to the Recycle Bin. Always asks you first."]] },
  { id: "browser", name: "Browser", connect: "Built in", color: "#b892ff", icon: "globe",
    reads: [["Search the web", "Search and get a list of results."], ["Open and read", "Open a site and read what’s on the page."]],
    changes: [["Click, type and choose", "Click buttons, fill in forms, pick options, press keys."], ["Upload a file", "Attach one of your saved files to a form, like your résumé."]] },
  { id: "projects", name: "Projects", connect: "Built in", color: "#ff7eb6", icon: "folder",
    reads: [["Read a project", "Read the files of something Mavo built for you."]],
    changes: [["Create and write", "Make a project folder and write its files."], ["Run a script", "Run its Python or Blender script. Always asks you first."]] },
  { id: "windows", name: "Windows", connect: "Built in", color: "#5ec8f2", icon: "window",
    reads: [["See open apps", "Which apps and windows are open."]],
    changes: [["Focus, type and press keys", "Bring an app to the front, type, or press a shortcut."], ["Volume and music", "Change the volume; play, pause or skip."], ["Lock, sleep, shut down", "Shutting down gives a 60-second warning you can cancel."], ["Speak", "Say something out loud."]] },
  { id: "terminal", name: "Terminal", connect: "Built in", color: "#e9e9e9", icon: "terminal",
    reads: [],
    changes: [["Run a command", "Each command is checked for safety before it runs."]] },
  { id: "you", name: "Reminders and alerts", connect: "Built in · Telegram optional", color: "#3ddc97", icon: "bell",
    reads: [],
    changes: [["Remind you", "A reminder at a time, on your desktop or in Telegram."]] },
];
