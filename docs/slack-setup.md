# Setting up Slack for Mavo

Mavo connects to Slack through **Slack's official MCP server** (`https://mcp.slack.com/mcp`).
People sign in with Slack in their browser (OAuth 2.0 with PKCE), and Mavo acts with *their*
user token: it sees what they can see, and messages are sent as them.

Unlike Notion, Slack has **no self-registration** for MCP clients. Every sign-in needs the
**Client ID of a Slack app**. So someone has to create that app once:

| Who | What they do | Who can then connect |
| --- | --- | --- |
| **Mavo's publisher** (you) | Create *Mavo's* Slack app, list it in the Slack Marketplace, build its Client ID into Mavo | Everyone: they just click **Connect Slack** |
| **A company** | Create its own internal app, paste the Client ID into Mavo | People in that one workspace |

Both use the same app settings (part 1). The difference is only where the Client ID goes (part 2)
and whether the app is published (part 3).

> **Slack's rule:** only apps **published in the Slack Marketplace** or **internal** to a
> workspace may use the MCP server. Unlisted distributed apps are refused. Until Mavo's app is
> approved, Mavo's Slack card says *Coming soon*.

---

## Part 1: Create the Slack app (about 5 minutes)

### Option A: from a manifest (fastest)

1. Go to **https://api.slack.com/apps** → **Create New App** → **From a manifest**.
2. Pick the workspace to develop in.
3. Choose **JSON**, paste the manifest below, then **Next** → **Create**.

```json
{
  "display_information": {
    "name": "Mavo",
    "description": "Your desktop assistant's agents, reading and acting in Slack as you.",
    "background_color": "#111111"
  },
  "oauth_config": {
    "redirect_urls": ["http://localhost:47821/callback"],
    "scopes": {
      "user": [
        "search:read.public", "search:read.private", "search:read.im", "search:read.mpim",
        "search:read.files", "search:read.users",
        "channels:history", "groups:history", "im:history", "mpim:history",
        "channels:read", "groups:read", "im:read", "mpim:read",
        "users:read", "chat:write", "reactions:read", "reactions:write",
        "files:read", "canvases:read", "canvases:write"
      ]
    },
    "pkce_enabled": true
  },
  "settings": {
    "org_deploy_enabled": false,
    "socket_mode_enabled": false,
    "token_rotation_enabled": false
  }
}
```

### Option B: by hand

1. **https://api.slack.com/apps** → **Create New App** → **From scratch**. Name it (e.g. *Mavo*), pick
   the workspace.
2. **OAuth & Permissions → Redirect URLs** → **Add New Redirect URL**:
   `http://localhost:47821/callback` → **Add** → **Save URLs**.
3. **OAuth & Permissions → PKCE** → turn it **on**.
4. **OAuth & Permissions → Scopes → User Token Scopes**: add every scope in the manifest's
   `"user"` list above. Add **no bot scopes**: Mavo doesn't use a bot, and Slack refuses bot scopes
   for desktop (PKCE) sign-ins.

### Turn on MCP access (required)

In the app's settings, open **Agents & AI Apps** (the left sidebar; its page is
`https://api.slack.com/apps/<your app ID>/app-assistant`) and turn on **Slack MCP server access**.
Without it, Slack refuses every sign-in with *"App is not enabled for Slack MCP server access"*.

### Things to know about these settings

- **Redirect URL, exactly as written.** Mavo listens on `localhost`, port **47821**, path
  `/callback`, for the moment of sign-in only. Slack matches the port exactly. Don't use
  `127.0.0.1`, and don't use https.
- **PKCE can't be turned off.** Turning it on makes the app a *public client*. That's what Mavo
  needs, since a desktop app can't keep a secret. Only Slack support can undo it. With PKCE,
  sign-ins last **30 days** and Mavo renews them by itself.
- **The Client Secret is never used.** Don't copy it anywhere, and never put it in Mavo or `.env`.
- **The scopes match what Mavo offers:** search; read channels, threads and DMs; send messages;
  reactions; files and canvases. Each action still has its own permission in Mavo, and sending asks
  first unless the person allows it.

### Copy the Client ID

**Basic Information → App Credentials → Client ID**. It looks like `1234567890123.1234567890123`.

---

## Part 2: Give Mavo the Client ID

### For everyone (Mavo's own app): build it in

Pick one:

- **In `.env`** (development, or a self-built copy): add the line below, then restart Mavo.

  ```
  MAVO_SLACK_CLIENT_ID=1234567890123.1234567890123
  ```

- **In the release build**: set it in `backend/src/mavo/mcp_connectors.py`:

  ```python
  BUILT_IN_CLIENT_IDS: dict[str, str] = {"slack": "1234567890123.1234567890123"}
  ```

A Client ID isn't a secret. With PKCE it's safe to ship inside the app.

### For one company (its own internal app): paste it in Mavo

**Connect → Slack → Use your own Slack app** → paste the Client ID → **Save** → **Connect Slack**.
That ID is used only on that computer. Leaving the field empty and saving switches back to Mavo's
built-in app.

---

## Part 3: Test it, then publish

### Test in your own workspace

1. In the Slack app settings, **Install App** → **Install to Workspace** (or let the first sign-in
   install it).
2. Start Mavo → **Connect** → **Connect Slack**. Your browser opens Slack. Choose the workspace and
   click **Allow**.
3. You'll see *"Mavo is connected"*. The Slack card says **Connected**, and its actions (*Search
   Slack*, *Read a channel*, *Send a message*, …) turn on.
4. Try it with an agent, for example: *"Every morning at 9, summarise what I missed in #general"*.

For a **company's internal app**, you're done: everyone in that workspace can connect.

### Publish to the Slack Marketplace (so everyone can connect)

Slack lets unlisted public apps install in other workspaces, but **refuses them on the MCP
server**, so Mavo's app has to be listed:

1. **Manage Distribution** → finish the checklist → **Activate Public Distribution**.
2. **Submit to the Slack Marketplace**. Slack reviews the app, including each scope and why it's
   needed. Use the scope list above; each one maps to a Mavo action.
3. Once approved, ship the Client ID built in (part 2). Mavo's Slack card stops saying *Coming
   soon* and shows **Connect Slack** for everyone.

---

## For workspace admins

- **Approval:** if the workspace requires app approval, the first person to connect sees *"Request
  to install"*. An admin approves **Mavo** once in **Manage apps**, through Slack's standard app
  approval.
- **IP allowlists** and **audit logs** apply to Mavo's requests like any other app's.
- **Removing it:** **Manage apps → Mavo → Remove app** signs everyone out. Each person can also
  click **Disconnect** in Mavo.

---

## Troubleshooting

| What you see | Why | Fix |
| --- | --- | --- |
| Card says **Coming soon** | Mavo has no Slack Client ID | Part 2 |
| *App is not enabled for Slack MCP server access* | MCP access is off for the app | **Agents & AI Apps** → turn on MCP server access (part 1) |
| `bad_redirect_uri` / *redirect_uri did not match* | Redirect URL missing or different | Add `http://localhost:47821/callback` exactly (part 1) |
| *redirect_uri must use HTTPS* | PKCE is off | Turn on PKCE (part 1) |
| `invalid_scope` / *bot scopes not allowed* | Bot scopes on the app | Use **user** token scopes only |
| *App not approved* / *Request to install* | Workspace requires approval | An admin approves it (see above) |
| Signs in, then Slack refuses the MCP server | App is distributed but not in the Marketplace | Use it as an internal app, or publish it (part 3) |
| `unapproved_scope` | Marketplace app, scope still in review | Wait for Slack's review, or remove the scope |
| Signed out after a month | PKCE sign-ins last 30 days if unused | Click **Connect Slack** again |
| Port 47821 busy | Another program is using it | Close it and try again |

Details of any failure are in Mavo's log: `%LOCALAPPDATA%\dev.mavo.desktop\logs\backend.log`.

---

## What Mavo asks Slack for, and why

| Mavo action | Read or change | Slack scopes |
| --- | --- | --- |
| Search Slack | Read | `search:read.public`, `search:read.private`, `search:read.im`, `search:read.mpim`, `search:read.files`, `search:read.users` |
| Read a channel or thread | Read | `channels:history`, `groups:history`, `im:history`, `mpim:history` |
| Find channels and people | Read | `channels:read`, `groups:read`, `im:read`, `mpim:read`, `users:read` |
| Read files and canvases | Read | `files:read`, `canvases:read` |
| See reactions | Read | `reactions:read` |
| Send a message | Change (asks first) | `chat:write` |
| Add a reaction | Change (asks first) | `reactions:write` |
| Write a canvas | Change (asks first) | `canvases:write` |

Sources: Slack's [MCP server](https://docs.slack.dev/ai/slack-mcp-server) and
[PKCE](https://docs.slack.dev/authentication/using-pkce/) documentation.
