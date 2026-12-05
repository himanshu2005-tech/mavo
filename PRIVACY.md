# Mavo Privacy Policy

Last updated: 17 November 2026 · Developer preview

Mavo is a local-first Windows assistant maintained by the Mavo project contributors.
This notice describes the reference desktop application and its optional Mavo Core
service. Local-first does not mean that every feature stays offline. Your selected
models, connected accounts and enabled actions determine what leaves your computer.
A separately hosted or modified distribution must identify its operator and disclose
its own hosting, logging, retention and data-processing arrangements.

## Information Mavo handles

- **Your workspace:** conversations, Crew instructions and configuration, tasks,
  schedules, preferences, working memory, checkpoints, questions, permissions and
  execution history. Files you explicitly add to Knowledge may be copied and indexed.
- **Credentials:** model API keys, provider authorization tokens, optional Telegram
  bot credentials and any supported saved website login. Do not put passwords, API
  keys or other secrets in chat; chat is not a credential vault.
- **Optional account information:** Google sign-in identity and authorized account
  data. Firebase sign-in is separate from consent to Gmail, Calendar or other services.
- **Connected resources:** Gmail senders, subjects and message contents when allowed;
  Calendar events; Tasks; Drive file metadata, not document contents; saved Contacts;
  and supported YouTube metadata when connected. GitHub access covers selected
  repositories and supported issue, pull-request and CI metadata. Writes require the
  corresponding access and action settings.
- **Device and browser information:** permitted CPU, memory, battery and storage
  readings; approved file or application data; and pages opened in Mavo's separate
  browser. Browser replay traces can contain page snapshots and screenshots, including
  personal information visible on those pages. Browser sessions can retain cookies
  and local storage.
- **Location and notifications:** device coordinates only after you enable location
  and grant the operating-system permission; destination names or coordinates you
  request for weather; and reports delivered to the desktop or an optional linked
  Telegram chat.

Connecting an account does not enable every Crew to use it. Account consent,
resource settings, Crew grants, agent restrictions and action policies are separate
boundaries. Only supported features are available; this notice does not promise
access to every product from a connected provider.

## Why information is used

Mavo uses this information to answer your requests, configure and run your Crew,
evaluate triggers, retrieve permitted resources, preserve ongoing work, execute
authorized actions, deliver updates and diagnose failures. It keeps local audit
records so you can inspect what happened. The reference app has no advertising or
behavioral-analytics SDK and no feature that sells your personal information.

Mavo does not contain a model-training service. It does not use your workspace or
Google Workspace information to train, improve or develop generalized AI models.
Do not enable a cloud data flow unless that provider's terms and account settings
are appropriate for the information being processed.

## What stays on your computer

Workspace records are stored locally, principally in SQLite. On Windows, supported
secrets are protected using DPAPI-backed credential storage. **The SQLite database,
browser profiles and browser replay traces are not an encrypted vault.** A person or
program with sufficient access to your Windows account may be able to read them.
Use Windows account protection and device encryption where appropriate.

Using a genuinely local Ollama endpoint keeps inference at that endpoint. An Ollama
server configured on another computer is a network service, not on-device processing.
External connectors, websites and notification services still make network requests
even when you use a local model. No storage or security measure guarantees absolute
protection.

## What can leave your computer

- **Selected AI routes:** when you use a cloud route, relevant prompts, conversation
  context, authorized resource excerpts, tool results and requested outputs may be
  sent to that provider. Routing services such as AIRouter or OpenRouter may pass
  requests to an underlying model provider. Those services' retention, training and
  international-processing terms depend on their policies and your account settings.
  Mavo cannot promise zero retention or control copies already sent to them.
- **Optional Mavo Core:** when selected, its publisher service receives authenticated
  requests, conversation/setup text and relevant configuration/connection metadata
  to coordinate work. Do not paste secrets or private content you do not want
  processed there. The reference coordinator does not automatically forward your
  agent API keys or entire inbox to this service.
- **Sign-in and authorization:** Google/Firebase and GitHub receive information needed
  to authenticate you and authorize their services. Some distributions use a Mavo
  publisher service to exchange or refresh Google authorization credentials. Those
  credentials pass through that service to complete authorization; this is not an
  entirely device-only flow. Production hosting must use HTTPS.
- **Resource providers:** Google, GitHub, weather/geocoding providers, selected feeds
  and visited websites receive requests needed for the features you enable. Weather
  queries may disclose a requested place or approximate coordinates. Network services
  ordinarily receive your IP address and request metadata.
- **Messages and actions:** an email you authorize goes to its recipients; a GitHub
  comment goes to the selected repository; and an enabled Telegram update goes to
  your linked chat. These disclosures may not be reversible. Desktop updates can be
  visible to other people looking at your screen.

The reference publisher implementation keeps response caches for approximately ten
minutes and request/quota records for up to seven days, with cleanup performed as
requests are processed. Infrastructure logs, backups and third-party retention are
separate; a public operator must publish their actual arrangements. Signing in alone
does not mean that Mavo backs up your entire workspace to Firebase.

## Google Workspace information and limited use

Google Workspace information is used for the user-facing features you request, not
for advertising, resale or training non-personalized AI/ML models. Its processing
and any permitted transfer must follow the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)
and the [Google Workspace user data and developer policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy),
including their Limited Use requirements. Human access must be limited to the
exceptions those policies permit, such as your explicit consent for a support case.

A cloud route must be configured on compatible terms before it receives Google
Workspace information. This preview does not certify every third-party route's
practices or claim that Google has verified or approved this application. Public
distribution requires the applicable provider review and security requirements;
publishing this policy does not by itself satisfy them.

## Your choices, revocation and deletion

Chat headers offer **Disappear after 24h** (the default) or **Keep chat history**
for this account's chats on this computer. Completed conversation messages expire
after 24 hours, not at midnight. Busy conversations, unfinished setups and unanswered
requests stay until settled. Cleanup runs while Mavo is running and signed in, and when chats are
read; it catches up after a restart. Turning expiry off does not restore messages
already removed. Scheduled reports disappear from the room's chat view on the same
window but remain in execution history. Saved facts, preferences, permissions, work
records, audit events, browser data and backups do not expire with chat messages.
This is not secure erasure and does not remove copies held by external providers.

You can stop a Crew, disable its capabilities, change its model route, disconnect
accounts, mute notifications and delete supported chats, agents or saved Knowledge
items through the application. Revoking access prevents new authorized use; it does
not undo an email already sent or remove data already received by another service.
Google Workspace connection and Firebase/Mavo Core sign-in are separate: signing out
is not the same as revoking every provider grant or deleting the identity account.

Connection removal clears supported local tokens and associated caches/results as
described by that connector. User-entered conversation text, audit records, browser
profiles, logs, backups and previously shared copies can remain. Local records do
not all have an automatic expiration date. Uninstalling Mavo may leave its application
data behind. For a complete device reset, quit Mavo and review its application-data,
browser-profile, replay and backup locations before removing them; do not delete
arbitrary Windows folders. No universal one-click secure erase or complete export
is promised in this preview.

Use the provider's own account controls to finish remote revocation or request
deletion from that provider. Depending on applicable law, you may have rights to
access, correct, delete or restrict processing of your information and to complain
to the relevant authority. A public operator must provide an appropriate private
contact and explain how those requests are handled.

## Contact and updates

**Privacy and deletion requests: hello.mavodev@gmail.com**

Contact the Mavo maintainers at that address to ask about this notice or request
help with access, correction or deletion. Identify the Mavo distribution you use
and the request; do not send passwords, tokens or copies of your inbox. We may ask
for the minimum information needed to verify ownership and identify records we
control. We cannot remotely erase files on your computer or data held by an
independent provider. Support correspondence is processed in that Google-hosted
mailbox to handle your request; this preview has no automated support-email
retention schedule. You can request removal of that correspondence separately.

For non-sensitive project questions, contact the maintainers through the
[Mavo repository](https://github.com/himanshu2005-tech/mavo).
**Do not post emails, account identifiers, tokens or other personal information in
public issues.** Before public release, the distributor must add its operator identity
and verify its privacy-contact process, publish this notice at an accessible URL,
and review its legal and provider obligations.

Material changes to data flows should be reflected in an updated notice and any
required in-app consent. Reading this policy is not a resource grant, an action
approval or acceptance of new access.
