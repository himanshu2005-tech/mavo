# Connecting your apps to Mavo

Mavo works with your apps only after you connect them, and each agent still asks for exactly
what it needs before it starts. You can disconnect any app at any time.

Everything here happens in **Mavo → Connect**.

---

## How connecting works

- **You sign in on the app's own website**, in your browser. Mavo never sees your password.
  (This is OAuth 2.0, the standard "Sign in with…" approval.)
- **Mavo keeps the sign-in encrypted on this computer**, locked to your Windows account.
- **Connecting doesn't let agents do anything yet.** Each agent lists what it will read and what
  it may change on its setup card, and nothing is allowed until you press **Turn it on**.
- **Changes ask first** (sending, creating, editing), unless you allow that action for an agent.
- **You can limit an app for every agent** in **Resources → Access**: *Off*, *Read only*, or
  *Read and change*.

---

## Google (Gmail, Calendar, Tasks, Drive)

1. Click **Connect Google**.
2. Sign in with Google and approve what Mavo asks for.
3. Done. Agents can now watch your inbox, read your calendar, and so on, once you allow them.

---

## Notion

1. Click **Connect Notion**.
2. Your browser opens Notion. Choose the workspace and click **Allow access**.
3. You'll see "Mavo is connected. You can close this tab." Back in Mavo, the Notion card says
   **Connected**.

**What agents can do:** search Notion, read pages, query databases (read); create pages, edit
pages, comment (changes, which ask first).

**If it doesn't work**

- You must be a **member** of the workspace. Guests can't connect apps.
- In company workspaces, an admin can block new connections. Ask them to allow Mavo.
- Signed out after a while? Click **Connect Notion** again. Mavo renews the sign-in
  automatically, but Notion ends it after 180 days.

---

## Slack

Slack is **coming soon** for everyone: Mavo's Slack app is being reviewed by Slack. Until then,
the Slack card shows *Coming soon*.

**Companies with their own Slack app** can connect today:

1. Go to **api.slack.com/apps** → **Create New App** → **From scratch**. Name it, pick your
   workspace.
2. **OAuth & Permissions → Redirect URLs:** add `http://localhost:47821/callback` and save.
3. **OAuth & Permissions:** turn on **PKCE**. (Mavo then needs no secret. Slack can't undo this
   setting; sign-ins renew every 30 days, automatically.)
4. **User Token Scopes:** add
   `search:read.public search:read.private search:read.im search:read.mpim search:read.files
   search:read.users channels:history groups:history im:history mpim:history channels:read
   groups:read im:read mpim:read users:read chat:write reactions:read reactions:write files:read
   canvases:read canvases:write`
5. Copy the **Client ID** from **Basic Information** (not the secret).
6. In Mavo, on the Slack card, open **Use your own Slack app**, paste the Client ID, **Save**,
   then **Connect Slack** and approve in the browser.

Your workspace admin may need to approve the app once. The full walkthrough, with a ready-made app
manifest and troubleshooting, is in [Setting up Slack](slack-setup.md).

**What agents can do:** search Slack, find channels, read channels and threads (read); send
messages and add reactions (changes, which ask first). Messages are sent **as you**.

---

## WhatsApp

Mavo links to WhatsApp the way WhatsApp Web does: you scan a code with your phone once.

> **Read this first.** WhatsApp doesn't officially support linking apps like this to personal
> accounts. Mavo uses Baileys, an open-source WhatsApp Web library. Accounts that send a lot of
> messages, or messages that look automated, can be **banned by WhatsApp**. Use it for your own
> replies and reminders, never for bulk messages. If that risk isn't OK for your number, don't
> connect it.

1. Click **Connect WhatsApp**. A QR code appears on the card.
2. On your phone, open WhatsApp → **Settings** (iPhone) or **⋮** (Android) → **Linked devices** →
   **Link a device**, and point the phone at the code.
3. The card says **Connected** with your name. Your phone keeps working as usual.

Mavo reconnects by itself every time it starts; you won't scan again unless you unlink it.

**What agents can do:** read the messages you get (read); send a message as you (changes, which
ask first). An agent can also **run when a message arrives**, the same way an agent can run when
an email arrives. For example: *"When someone messages me on WhatsApp, tell me who and what they
want"*, or *"When Mom messages me, remind me to call her back in an hour"*.

Only messages that arrive **while Mavo is running** are seen. Your own messages, status updates,
channels and history from before you connected are never read.

**If it doesn't work**

- *"WhatsApp needs Node.js"*: install Node.js 20 or later from nodejs.org, then restart Mavo.
- *"WhatsApp's link isn't set up"*: run `scripts\setup.ps1` again (it installs the link).
- The QR code expired: it refreshes on its own every ~20 seconds; just scan the new one.
- *"WhatsApp unlinked this computer"*: you (or WhatsApp) removed the device. Click
  **Connect WhatsApp** and scan again.

**Where it's kept:** the link's keys are in Mavo's data folder (`whatsapp\`), on this computer
only. **Disconnect** unlinks the device on WhatsApp's side and deletes them. You can also remove
it from your phone: **Linked devices** → *Mavo (Windows)* → **Log out**.

---

## GitHub

1. Click **Connect GitHub** and follow the steps (a short code to enter on github.com).
2. Choose which repositories Mavo may see. Agents never see the others.

---

## Telegram

Lets you talk to Mavo and its agents from your phone, and get alerts there.

1. In Telegram, open **@BotFather**, send `/newbot`, and follow the steps.
2. Copy the bot's token into Mavo's **Telegram** card.
3. Mavo shows a 6-digit code: send it to your new bot. Only that chat is ever listened to.

---

## Disconnecting

Click **Disconnect** on the app's card. Mavo deletes its sign-in from this computer, and agents
that used the app stop until you connect it again. To also remove Mavo on the app's side, see
that app's settings (for example Notion → Settings → Connections, Google → Security →
Third-party access).

---

## Something went wrong?

The card says what happened in plain words, for example "Sign-in was declined" or
"Notion refused access". Most problems go away by clicking **Connect** again. If one keeps
happening, the details are in Mavo's log (`%LOCALAPPDATA%\dev.mavo.desktop\logs\backend.log`).
