/* What Mavo shows a person is in everyday words. Its actions have internal names ("gmail.send",
   "calendar.create"), and a model sometimes writes its own ("send_mail", "create_event"); none
   of them should reach the screen as they are. */

/** Each action, said simply. */
export const ACTION_WORDS: Record<string, string> = {
  "gmail.send": "Send an email",
  "gmail.draft": "Write an email draft",
  "gmail.archive": "Archive an email",
  "gmail.trash": "Move an email to the bin",
  "gmail.mark_read": "Mark an email as read",
  "gmail.mark_unread": "Mark an email as unread",
  "gmail.star": "Star an email",
  "gmail.unstar": "Unstar an email",
  "gmail.to_inbox": "Move an email back to the inbox",
  "calendar.create": "Add an event",
  "calendar.update": "Change an event",
  "calendar.delete": "Delete an event",
  "calendar.invite": "Add an event and invite people",
  "tasks.create": "Add a task",
  "tasks.update": "Change a task",
  "tasks.complete": "Mark a task done",
  "tasks.delete": "Delete a task",
  "github.create_issue": "Open a GitHub issue",
  "github.comment": "Comment on GitHub",
  "browser.open": "Open a web page",
  "browser.read": "Read a web page",
  "browser.fetch": "Read a web page or PDF",
  "browser.search": "Search the web",
  "browser.navigate": "Find a page on a site",
  "browser.click": "Click on a web page",
  "browser.double_click": "Double-click on a web page",
  "browser.fill": "Type into a web page",
  "browser.scroll": "Scroll a web page",
  "browser.hover": "Point at something on a web page",
  "browser.drag": "Drag on a web page",
  "browser.press": "Press a key on a web page",
  "browser.wait": "Wait for a web page",
  "browser.screenshot": "Take a screenshot",
  "browser.close": "Close the browser",
  "terminal.run": "Run a command",
  "project.create": "Make a project folder",
  "project.write": "Write a project file",
  "project.read": "Read project files",
  "project.run": "Run a script",
  "windows.list": "Find open windows",
  "windows.focus": "Switch to a window",
  "windows.minimize": "Minimise a window",
  "windows.type": "Type text",
  "windows.key": "Press a key",
  "helper.ask": "Ask a helper agent",
  "browser.upload": "Attach a saved file",
  "browser.select": "Choose an option on a web page",
  "windows.sleep": "Put the computer to sleep",
  "windows.shutdown": "Shut down the computer",
  "windows.clean_temp": "Delete old temp files",
  "device.storage": "Check disk space",
  "gmail.read": "Read your email",
  "calendar.read": "Read your calendar",
  "tasks.read": "Read your to-dos",
  "whatsapp.read": "Read WhatsApp",
  "slack.read": "Read Slack",
  "notion.read": "Read Notion",
  "device.read": "Check the computer",
  "finish": "Answer",
  "windows.lock": "Lock the computer",
  "windows.volume": "Set the volume",
  "windows.media": "Play, pause or skip music",
  "windows.speak": "Say something aloud",
  "notes.find": "Search your notes",
  "notes.read": "Read a note",
  "notes.write": "Write a note",
  "files.list": "List a folder",
  "files.find": "Find files",
  "files.read": "Read a file",
  "files.write": "Write a file",
  "files.copy": "Copy files",
  "files.move": "Move or rename files",
  "files.backup": "Back up a folder",
  "files.delete": "Delete files",
  "notion.search": "Search Notion",
  "notion.fetch": "Read a Notion page",
  "notion.query_database": "Look through a Notion database",
  "notion.create_page": "Add a Notion page",
  "notion.update_page": "Edit a Notion page",
  "notion.comment": "Comment in Notion",
  "notion.read_comments": "Read Notion comments",
  "notion.find_people": "Find people in Notion",
  "notion.move_page": "Move a Notion page",
  "notion.duplicate_page": "Copy a Notion page",
  "notion.create_database": "Make a Notion database",
  "slack.search": "Search Slack",
  "slack.find_channels": "Find Slack channels",
  "slack.read_channel": "Read a Slack channel",
  "slack.read_thread": "Read a Slack thread",
  "slack.send_message": "Send a Slack message",
  "slack.react": "React in Slack",
  "slack.my_channels": "List your Slack channels",
  "slack.find_people": "Find people in Slack",
  "slack.read_profile": "Read a Slack profile",
  "slack.channel_members": "See who is in a Slack channel",
  "slack.read_file": "Read a Slack file",
  "slack.read_canvas": "Read a Slack canvas",
  "slack.draft_message": "Draft a Slack message",
  "slack.schedule_message": "Schedule a Slack message",
  "slack.create_canvas": "Make a Slack canvas",
  "slack.update_canvas": "Edit a Slack canvas",
  "whatsapp.read_messages": "Read WhatsApp messages",
  "whatsapp.send_message": "Send a WhatsApp message",
  "whatsapp.list_chats": "See your WhatsApp chats",
  "whatsapp.find_contact": "Find someone on WhatsApp",
  "whatsapp.check_number": "Check a number is on WhatsApp",
  "whatsapp.send_file": "Send a file on WhatsApp",
  "whatsapp.react": "React to a WhatsApp message",
  "user.remind": "Remind you",
};

/** A name a model made up ("send_mail", "createEvent") or Mavo's own, as plain words. */
export function humanize(name: string): string {
  const words = name
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/[._-]+/g, " ")
    .trim()
    .toLowerCase();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : name;
}

/** An action's name for the person: simple words, never its internal name. */
export function actionName(operation: string): string {
  if (operation.startsWith("google.") && !ACTION_WORDS[operation]) return actionName(operation.slice(7));
  return ACTION_WORDS[operation] ?? appAction(operation) ?? humanize(operation);
}

const APPS: Record<string, string> = { notion: "Notion", slack: "Slack", whatsapp: "WhatsApp", gmail: "Gmail", calendar: "Calendar", github: "GitHub", telegram: "Telegram" };
/** An app's action not in the list yet ("notion.archive_page"): "Archive page in Notion". */
function appAction(operation: string): string | undefined {
  const [app, verb] = operation.split(".", 2);
  if (!verb || !APPS[app]) return;
  return `${humanize(verb)} in ${APPS[app]}`;
}

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);
// Mavo's own action names ("gmail.send"), anywhere in a sentence but never inside a link,
// a file name or an address.
const OWN = new RegExp(
  "(?<![\\w/@.-])(" + Object.keys(ACTION_WORDS).map(k => k.replace(/\./g, "\\.")).join("|") + ")(?![\\w/@-]|\\.\\w)",
  "g",
);
// Names a model invents for tools: a verb, an underscore, then words ("send_mail", "create_event").
const MADE_UP = /(?<![\w/@.-])((?:send|create|add|delete|remove|update|edit|read|get|list|fetch|search|open|reply|post|mark|move|archive|schedule|invite|comment|run|write)_[a-z][a-z_]*)(?![\w/@-]|\.\w)/g;

/** A sentence with any technical action name said plainly. Links, paths and addresses are left as
 *  they are. */
export function plainText(text: string): string {
  if (!text || (!text.includes(".") && !text.includes("_"))) return text;
  return text
    // An agent's progress line, "Action browser.open: completed", as "Open a web page: completed".
    .replace(/\bAction ([a-z]+\.[a-z_]+): /g, (_, op: string) => actionName(op) + ": ")
    .replace(OWN, (_, op: string) => lower(actionName(op)))
    .replace(MADE_UP, (_, name: string) => lower(humanize(name)));
}
