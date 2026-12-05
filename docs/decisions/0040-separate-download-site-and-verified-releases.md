# ADR 0040: Separate download site and verified installer metadata

Date: 2026-11-16
Status: Accepted

## Context

Mavo needs a consumer-facing React introduction and Windows download flow. The desktop
already has React, native authenticated IPC, private publisher configuration, account
credentials and SQLite data. Reusing its runtime or exporting the whole repository to
a website would introduce needless exposure. No public installer exists yet, and the
release sidecar requires a real public HTTPS coordinator endpoint.

## Decision

Keep the download site in a separate `website/` React/Vite package with no backend,
API token, account login, telemetry SDK or desktop data requests. Its code-native
workspace illustration is explicitly labelled; it is not a fabricated live session.
Bundle the canonical public privacy notice through an explicit one-file copy, not
access to arbitrary repository files. Build with a restrictive production CSP.

Represent release availability with validated static metadata. An absent or invalid
asset leaves the download unavailable and links to real GitHub release updates.
The release preparation script accepts only the exact versioned installer, valid
timestamped Authenticode signature, expected publisher and a matching published
GitHub size and SHA-256 digest. It does not upload an executable or bypass desktop
publisher validation. The browser trusts reviewed release metadata, not an invented
in-browser Authenticode check.

Host the initial Site privately. Publish only an explicit sanitized website source
allowlist from an ignored, isolated checkout; do not commit the desktop workspace to
the Site repository. Changing the audience or releasing the installer is a separate
operator decision. The desktop repository is not committed or pushed by this workflow.

## Security and verification

Patch known npm/Python advisories, bound DOCX XML inflation, reject malformed bearer
tokens and keep development credentials out of production frontend builds. Add
read-only CI dependency/boundary checks. Advisory scans are point-in-time checks,
not a proof of no vulnerabilities. The Windows Rust graph is checked separately
from the full lockfile, whose GTK findings remain relevant to future Linux support.

Tests cover the release manifest, unavailable download state, public privacy rendering,
example tabs, five viewport widths and navigation without API/model traffic. The
unsigned-installer and production frontend-secret guards are tested to fail closed.
Positive signing/install/upgrade/uninstall verification still needs a real signed
installer and a clean Windows test environment.

## Consequences

The public product explanation can be iterated without starting the desktop or spending
AI credits. Users are never offered a nonexistent installer. Release publication needs
an explicit metadata refresh and website redeploy. Static host headers must be reviewed
on the selected host; the build also embeds CSP in HTML. Existing unsandboxed project
scripts, unencrypted workspace data and provider review requirements are not solved
by a download website. See `SECURITY.md` and `website/README.md`.
