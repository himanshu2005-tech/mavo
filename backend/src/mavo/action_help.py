"""What each action is, in one plain sentence, and what each group is for.

Shown wherever the person allows or reviews an action (Action rules, Connect cards), so "Notes",
"Files" and "Projects" are told apart without guessing. Every registered action must have one
(tests/test_action_help.py)."""

from __future__ import annotations

# group -> what it is for, said once at the top of the group
GROUPS = {
    "Mail": "Your Gmail: reading is set up in Connect; these are the changes an agent can make.",
    "Calendar": "Your Google Calendar: adding, changing and removing events.",
    "Tasks": "Your Google Tasks to-do list.",
    "GitHub": "Issues and comments in the GitHub repositories you chose.",
    "Notion": "Your Notion pages and databases, through Notion's own connection.",
    "Slack": "Your Slack messages, channels and canvases, as you.",
    "WhatsApp": "Your WhatsApp chats, linked like WhatsApp Web. Messages are sent as you.",
    "Notes": "Plain-text and Markdown notes (.md, .txt) in folders you choose, like an Obsidian "
    "vault. For any other kind of file, see Files.",
    "Files": "Any file or folder on this computer, only inside the folders you allow. Deleting "
    "goes to the Recycle Bin and always asks first.",
    "Projects": "Folders Mavo makes for things it builds for you (code, 3D models), and running "
    "their scripts, which always asks first.",
    "Browser": "Mavo's own browser window: opening sites, reading them, and clicking or typing "
    "on them for you.",
    "Windows": "Other apps on this computer, and the computer itself (volume, music, lock, sleep).",
    "Terminal": "Commands on this computer, each checked for safety before it runs.",
    "Agents": "Handing a small job to a one-time helper agent.",
    "You": "Reminders that come to you on the desktop or Telegram.",
}

ACTIONS = {
    # Mail (Gmail)
    "gmail.send": "Send a new email, or reply in a thread, from your Gmail.",
    "gmail.draft": "Write an email and leave it in Drafts for you to send.",
    "gmail.archive": "Take an email out of the inbox; it stays in All Mail.",
    "gmail.mark_read": "Mark an email as read.",
    "gmail.mark_unread": "Mark an email as unread so it stands out again.",
    "gmail.star": "Star an email.",
    "gmail.unstar": "Remove an email's star.",
    "gmail.to_inbox": "Bring an archived email back to the inbox.",
    "gmail.trash": "Move an email to Trash (Gmail deletes it after 30 days).",
    # Calendar
    "calendar.create": "Add an event to your calendar, just for you.",
    "calendar.invite": "Add an event and email invitations to the people on it.",
    "calendar.update": "Change an event's time, title or details.",
    "calendar.delete": "Remove an event from your calendar.",
    # Tasks
    "tasks.create": "Add a to-do to Google Tasks.",
    "tasks.update": "Change a to-do's title, notes or due date.",
    "tasks.complete": "Tick a to-do off as done.",
    "tasks.delete": "Remove a to-do.",
    # GitHub
    "github.create_issue": "Open a new issue in one of your chosen repositories.",
    "github.comment": "Comment on an issue or pull request.",
    # WhatsApp
    "whatsapp.read_messages": "Read your WhatsApp messages, received and sent, since it was "
    "connected.",
    "whatsapp.list_chats": "See your WhatsApp chats with messages lately.",
    "whatsapp.find_contact": "Find someone in your WhatsApp by name or number.",
    "whatsapp.check_number": "Check whether a phone number is on WhatsApp.",
    "whatsapp.send_message": "Send a text to a person or group, as you.",
    "whatsapp.send_file": "Send a photo or file to a person or group, as you.",
    "whatsapp.react": "React to a WhatsApp message with an emoji, as you.",
    # Terminal
    "terminal.run": "Run a command in a terminal on this computer, after a safety check.",
    # Browser
    "browser.open": "Open a website in Mavo's browser.",
    "browser.fetch": "Read a public page or PDF quickly, without opening the browser.",
    "browser.search": "Search the web and get a list of results.",
    "browser.navigate": "Find a page on a site by its name (\"the pricing page\") and go there.",
    "browser.read": "Read what's on the open page.",
    "browser.click": "Click a button or link on the page.",
    "browser.double_click": "Double-click something on the page.",
    "browser.hover": "Point at something to show its menu or tooltip.",
    "browser.drag": "Drag one thing onto another on the page.",
    "browser.fill": "Type into a box on the page (a form, a search box).",
    "browser.upload": "Attach one of your saved files to a form (like your résumé).",
    "browser.select": "Choose an option from a list on the page.",
    "browser.press": "Press a key on the page, like Enter.",
    "browser.scroll": "Scroll the page to see more.",
    "browser.wait": "Wait for the page to finish loading.",
    "browser.screenshot": "Take a picture of the page, or of one thing on it, to send you.",
    "browser.close": "Close Mavo's browser.",
    # Windows
    "windows.list": "See which apps and windows are open.",
    "windows.focus": "Bring an app's window to the front.",
    "windows.minimize": "Minimize an app's window.",
    "windows.type": "Type text into the app in front.",
    "windows.key": "Press a key or shortcut in the app in front (like Ctrl+S).",
    "windows.sleep": "Put the computer to sleep.",
    "windows.shutdown": "Shut down the computer, after a 60-second warning you can cancel.",
    "windows.clean_temp": (
        "Delete your Windows temp files older than some days (and empty the Recycle Bin if chosen)."
    ),
    "windows.lock": "Lock the computer (your apps stay open).",
    "windows.volume": "Change or mute the volume.",
    "windows.media": "Play, pause or skip whatever music or video is playing.",
    "windows.speak": "Say something out loud through the speakers.",
    # Notes
    "notes.find": "Search your notes by words and see matching lines.",
    "notes.read": "Read one note in full.",
    "notes.write": "Start a new note, or add to the end of one. Never replaces what's there.",
    # Files
    "files.list": "See what's in a folder.",
    "files.read": "Read a document (text, PDF, Word and similar).",
    "files.find": "Find files by name or by words inside them.",
    "files.move": "Move or rename files. Never replaces a file that's already there.",
    "files.copy": "Copy files. Never replaces a file that's already there.",
    "files.backup": "Save a folder as a .zip backup.",
    "files.write": "Make a new file, or add to the end of one.",
    "files.delete": "Move files to the Recycle Bin. Always asks you first.",
    # Projects
    "project.create": "Make a new project folder (in Documents\\Mavo Projects unless you choose).",
    "project.write": "Write or update a file inside a project.",
    "project.read": "Read a project's files.",
    "project.run": "Run a project's Python or Blender script. Always asks you first.",
    # Agents, You
    "helper.ask": "Hand a small piece of work to a one-time helper agent.",
    "user.remind": "Send you a reminder at a time.",
}


def describe(operation: str) -> str:
    """The sentence for an action: its own, else the connector's hint (Notion, Slack)."""
    if operation in ACTIONS:
        return ACTIONS[operation]
    from mavo.mcp_connectors import OPERATIONS

    if operation in OPERATIONS:
        return OPERATIONS[operation][1].hint
    return ""


def group_help(group: str) -> str:
    return GROUPS.get(group, "")
