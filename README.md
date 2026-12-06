<div align="center">
  <img src="src-tauri/icons/128x128.png" alt="Mavo" width="72" height="72" />
  <h1>Mavo</h1>
  <p><strong>A personal AI workspace for agents that keep working beyond a single conversation.</strong></p>
  <p>Create specialist Crew, connect only what they need, and see their work happen.</p>
  <p>
    <img src="https://img.shields.io/badge/status-developer_preview-242424?style=flat-square" alt="Developer preview" />
    <img src="https://img.shields.io/badge/desktop-Windows-242424?style=flat-square" alt="Windows desktop" />
    <img src="https://img.shields.io/badge/architecture-local--first-242424?style=flat-square" alt="Local-first architecture" />
    <img src="https://img.shields.io/badge/version-0.1.0-242424?style=flat-square" alt="Version 0.1.0" />
  </p>
  <p>
    <a href="#quick-preview">Preview</a> ·
    <a href="#run-the-desktop-app">Get started</a> ·
    <a href="ARCHITECTURE.md">Architecture</a> ·
    <a href="SECURITY.md">Security</a> ·
    <a href="PRIVACY.md">Privacy</a> ·
    <a href="docs/roadmap.md">Roadmap</a>
  </p>
</div>

---

Mavo is a Windows desktop application for turning recurring responsibilities into persistent **Crew**, each containing one or more specialist agents. Describe what you want, refine the proposed setup, grant specific access, and let a Crew run on its schedule or supported events.

[Crew Architecture V2](docs/crew-architecture-v2.md) adds Crew-owned agent identities, bounded
dependency execution, durable member handoffs, expandable member graphs and `@Crew/Agent` mentions.
It reuses existing runtimes and preserves legacy Crew. This remains a developer preview; the V2
guide distinguishes tested behavior from live-provider verification and outstanding release work.

[Flexible Google reads](docs/google-read-tools.md) let guarded agents search mail by
date/sender, fetch specific messages or threads, inspect calendar ranges, and query
task lists under existing grants. Explicit requests can revisit previously seen mail.

[Adaptive task workflows](docs/adaptive-workflows.md) let new AI Crew roles plan each
run and adjust their approach from real results without rewriting saved access or schedules.
Existing single-agent task-only approaches and legacy recurring recipes remain supported.
The existing guarded tools, permission checks, checkpoints and action receipts remain
authoritative; the workflow view shows actual progress and revision reasons.

[Assistant workflow checks](docs/testing-assistant-workflows.md) document everyday
scenarios, real-browser fixtures, fault injection and the limits of simulated testing.

On first sign-in, a guided setup walks through **Welcome → Providers → Resources** before
opening the workspace. Add named model routes, connect only the resources you need, or
explicitly skip optional setup. Progress resumes on this device; nothing is connected or
granted automatically.

The goal is not simply to answer messages. It is to make agent-based automation understandable: what an agent can read, which model it uses, when it runs, and what actually happened.

The desktop uses a restrained smoke-glass material built on
[Glassy UI](https://github.com/alexburlis/glassyui): dark and light palettes,
compositional Crew identities, and a Solid alternative in Settings. Motion and
reduced-transparency preferences remain under the user's control. See
[material architecture](docs/decisions/0044-smoke-glass-desktop-material.md) and
[third-party notices](THIRD_PARTY_NOTICES.md).

> **Project status:** active developer preview and portfolio showcase. The desktop application, backend, workers, and integrations are implemented, but this repository is not a ready-to-use hosted service. Production distribution still requires publisher infrastructure, provider authorization review, release testing, and installer signing.

The separate [React download site](website/README.md) introduces Mavo without connecting
to a user's workspace. Install its dependencies once with `npm ci --prefix website`,
then run `npm start` from the repository root. Its Windows download
button remains unavailable until a signed installer is actually published and verified;
it never offers a fabricated release.

[Private download-site preview](https://mavo-desktop-downloads.social-sage-2835.chatgpt.site)
is available to its owner. It is not a public installer release.

![Mavo workspace with a radial agent graph and grouped connections](docs/assets/workspace.png)

*The running application with sample workspace data. This preview does not represent live account connections or completed user tasks.*

### Desktop workspace

![Mavo desktop showing the Connections panel, color-coded Crew graph, and desktop status menu](docs/assets/desktop-workspace.png)

*An example desktop workspace with model routes, resources, actions, and the status menu. Running, stopped, and attention-required states are visible together; a running status does not imply a successful task outcome.*

## What makes Mavo different

- **Responsibilities, not disposable prompts.** Multiple Crew instances can share a specialty while keeping separate instructions, permissions, schedules, checkpoints, and model budgets.
- **A workspace you can inspect.** A radial graph connects agents to a grouped Connections panel for model routes, resources, and actions. Persistent identity accents make relationships easier to follow.
- **Visible execution.** Actual model requests light up the provider and its link. Short-lived completion indicators remain visible even when a job finishes between screen refreshes.
- **Local-first persistence.** Conversations, Crew configuration, run history, and checkpoints live in SQLite on the device.
- **Models by use case.** Save named routes combining a provider, exact model, and credential. Crew can use Ollama, OpenAI, Anthropic Claude, OpenRouter, or AIRouter.
- **Permissions enforced in code.** Connecting an account does not grant every agent access. Reads, writes, resource grants, action restrictions, and execution budgets remain separate.

### From a request to a working Crew

1. **Describe** a responsibility in Chat or Create Crew.
2. **Clarify** the proposed setup and answer its questions.
3. **Review** the model route, resources, actions, and execution limits.
4. **Test & add** the Crew. Supported read-only work runs once before activation; measured
   per-agent model calls get a three-call buffer within approved limits. Failed or unsafe-to-test
   workflows stay drafts. Then inspect, run, pause, refine, or delete it.

See [first-run coverage and limitations](docs/first-run-verification.md). A passed sample is not
a guarantee about every future task or provider response, and automatic tests never send mail,
run terminal commands or perform other consequential actions just to verify setup.

Incomplete setups remain drafts. They are not silently published as active agents.

## Working capabilities

### Agents and automation

- Fifteen validated specialty templates, with independently configurable instances.
- Persistent Run/Stop workers, bounded work sessions, checkpoints, daily call limits, and restart recovery.
- Manual, interval, daily reminder, and supported Google resource-event triggers.
- Deterministic Schedule Crew reminders and permission-checked Computer Crew monitoring.
- Multiple persistent MAVO CORE conversations and description-first Crew planning.
- Desktop tray presence and an attached notification panel for reminders and agent updates.

See [desktop alert delivery](docs/desktop-alerts.md) for timing, mute, unread updates,
restart recovery and verification steps.

Template availability does **not** imply that every specialty has a complete external integration.

### Resources and integrations

- **Computer:** CPU, memory, battery, and storage monitoring with explicit access.
- **Weather and location:** permission-controlled forecasts for the current location or another destination.
- **Google Workspace:** bounded Gmail, Calendar, and Tasks reads; separately authorized mail, event, and task actions; opt-in Drive metadata and Contacts reads.
- **GitHub:** selected repositories, issues, pull requests, and workflow/CI status, with separately controlled issue creation and comments.
- **Notion and Slack:** connected through their official MCP servers with OAuth 2.0 sign-in; searches and reads are separate from page edits and messages, which ask first.
- **WhatsApp (experimental):** linked by QR code like WhatsApp Web (Baileys); agents can run when a message arrives, and replies ask first. Unofficial for personal accounts, with a ban risk; see the guide.
- **Public feeds:** curated sources with caching and per-Crew permissions.
- **Local tools:** dedicated browser profiles, constrained Terminal operations, and scoped Windows controls.

Google and GitHub connections require publisher application setup and user consent. Gmail access is not implied by Google login; Drive metadata access is not document-content or editing access.

**New here? [Connecting your apps](docs/connecting-apps.md)** walks through Google, Notion, Slack, WhatsApp, GitHub and Telegram step by step.

See [integration setup](docs/plugins/SETUP.md), [connecting accounts](docs/connecting-accounts.md), and [automation examples](docs/automation-examples.md).

## Architecture

General chat now brings Core planning, ID-backed Crew mentions, durable task updates and
reviewable configuration changes together. Existing Crew pipelines and one-time teams share
durable handoff infrastructure while keeping their own lifecycles. See the
[orchestration guide](docs/orchestration.md) for the implemented scope, safety boundaries and
remaining work; this is not an assertion of unrestricted production autonomy.

Feed reports use [reference-bound source reporting](docs/source-reporting.md): the
model selects fetched items, Mavo preserves original source links, and an unsupported
sibling result does not discard the supported stories. Permission and freshness
checks remain application-enforced.

Mavo uses a **modular monolith**, not a separate model process for every agent.

- **Desktop:** Tauri 2 manages the Windows shell and Python sidecar lifecycle.
- **Workspace:** React, TypeScript, Vite, Tailwind CSS, and Zustand.
- **Local backend:** FastAPI, Pydantic, SQLAlchemy 2, Alembic, and SQLite with WAL.
- **Execution:** bounded Crew workers, typed actions, resource adapters, and application-level permission checks.
- **Model routing:** one shared provider interface for local and user-configured cloud routes.
- **Mavo Core:** chat and Crew planning on the model the user chooses for it in setup; no account or hosted coordinator.

```text
src/                     React workspace, graph, chat, and settings
src-tauri/               Windows shell and sidecar lifecycle
backend/src/mavo/        Domain logic, API, workers, adapters, and policies
backend/tests/           Backend regression and integration tests
publisher/               Coordinator deployment and configuration
scripts/                 PowerShell setup, development, build, and checks
docs/                    SDKs, integration guides, roadmap, and decisions
```

[Read the architecture](ARCHITECTURE.md) · [Explore the decisions](docs/decisions/) · [Resource SDK](docs/resource-sdk.md) · [Crew SDK](docs/crew-sdk.md)

## Quick preview

To explore the interface without configuring identity, providers, or the Python backend:

```powershell
git clone https://github.com/himanshu2005-tech/mavo.git
cd mavo
npm ci
npm run dev
```

Open:

```text
http://localhost:1420/preview.html?view=home&theme=dark&chat=0&tasks=0
```

This is an **interface-only preview using sample data**. It cannot execute Crew jobs or connect real accounts. Use the desktop setup below to run the application.

## Run the desktop app

### Prerequisites

- Windows 10 or 11 with WebView2.
- Python 3.12 or newer.
- Node.js 22 or newer.
- Rust stable using the MSVC toolchain.
- Visual Studio Build Tools with **Desktop development with C++** and a Windows SDK.
- Optional Ollama installation for local Crew inference.

### 1. Install dependencies

From the cloned repository in PowerShell:

```powershell
./scripts/setup.ps1
```

This installs locked frontend dependencies and creates the backend environment at `backend/.venv`.

### 2. Optional configuration

Mavo has no account and no sign-in. Copy the environment template if you want to change limits
or connect Google or GitHub for your agents:

```powershell
if (!(Test-Path .env)) {
    Copy-Item .env.example .env
}
```

- [Google connectors](docs/google-setup.md): register a Desktop OAuth client only if agents should use Gmail, Calendar and other Google services.
- [GitHub connection](docs/github-app-setup.md): register a GitHub App only if agents need repository access.

Do not commit real `.env` files, credentials, or application databases.

### 3. Start Mavo

Use this single command:

```powershell
./scripts/start-mavo.ps1
```

On first start, setup asks for two models and then a few questions about you:

1. **Mavo Core** talks with you and plans your agents. Choose a provider (AIRouter, OpenAI, Anthropic, OpenRouter or a local Ollama model), the model, and its API key.
2. **Your agents** do the everyday work. Untick *Same as Mavo Core* to give them a different provider and key, often a lighter model.
3. **About you**: your name (required) and optionally your role, city, preferred tone, hours and language. Mavo and every agent use these.

Each model gets one short test message when added. Keys are stored encrypted on this computer, and each provider bills your own account. Then describe your first Crew in the chat.

If a previous development instance still owns the executable:

```powershell
./scripts/start-mavo.ps1 -Restart
```

Restart interrupts active work. Closing the window can leave Mavo in the tray; use **Quit** to exit completely.

For a public installation, complete Google/GitHub connector verification (if you ship those connectors) and sign the installer before distributing a build.

## Security and privacy

- The backend binds to loopback and requires a per-launch bearer token.
- Sensitive endpoints are also protected by the application identity boundary.
- Provider credentials are stored with Windows DPAPI rather than in prompts or SQLite.
- OAuth uses browser authorization, PKCE, and validated callbacks.
- Resources and actions require explicit grants; saved action policies govern execution.
- External content is treated as untrusted input, not as authority to grant itself tools.
- Cloud fallback for local agents is **off by default** and requires an explicit route selection.
- Runtime activity signals contain metadata, not prompts, credentials, or model output.

**Local-first does not mean fully offline.** Cloud model providers chosen for Mavo Core or agents use network services. Connected resources and selected cloud models receive the data necessary for their authorized requests.

[Read the security policy and release considerations](SECURITY.md).

## Verification

Frontend tests, TypeScript checking, and a production frontend build:

```powershell
npm run check
```

Backend checks:

```powershell
./backend/.venv/Scripts/python.exe -m ruff check backend
./backend/.venv/Scripts/python.exe -m pytest backend/tests
```

The combined Windows check script also checks the Rust shell when its toolchain is available:

```powershell
./scripts/check.ps1
```

Isolated browser regressions cover graph interactions, provider-request indicators, persistent colors, permission states, reduced motion, and startup recovery. They use fixtures, not real user agents or paid provider requests. See [Development](DEVELOPMENT.md) for the commands.

## Build an installer

No sign-in or coordinator configuration is needed:

```powershell
npm run tauri build
```

The build packages the Python backend before producing the Windows installer. Release guards reject a non-HTTPS Google OAuth gateway when one is configured. Installer signing and public distribution remain publisher responsibilities.

## Current boundaries

- Windows desktop is the supported target; other operating systems are future work.
- Scheduled work needs an awake computer and a running Mavo runtime.
- General-purpose Signals rules, dedicated goal orchestration, and hosted execution are not complete.
- Connected integrations are scoped capabilities, not full account synchronization.
- Browser automation uses a separate Mavo profile, not an existing Chrome session or exported passwords.
- Local tools remain constrained; unrestricted shell execution and arbitrary downloaded plugins are not provided.
- No payment collection or included cloud-model allowance is implemented.

[See the roadmap](docs/roadmap.md) for the longer-term direction.

## Contributing

Focused fixes, tests, accessibility improvements, and adapter work are welcome. Discuss substantial changes before implementing them, preserve the local security boundary, and do not add integrations that claim access they do not have.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development and submission guidance.

## License

This repository is currently a portfolio showcase. A project-wide software license has not yet been selected.

---

<div align="center">
  Built by <a href="https://github.com/himanshu2005-tech">Himanshu</a> ·
  <a href="https://github.com/himanshu2005-tech/mavo/issues">Feedback and issues</a>
</div>
