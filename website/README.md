# Mavo download site

A standalone React + TypeScript + Vite site. It does not connect to the desktop API,
request account access, collect forms, ship runtime credentials, or embed real user
workspace screenshots. The interactive workspace is clearly labelled as an illustration.

From the repository root, install the website dependencies once, then start React:

```sh
npm ci --prefix website
npm start
```

Or, from this `website` folder, use `npm ci` once and then `npm start`.
No PowerShell script, Rust, Python, desktop backend or account configuration is needed.
The root `npm start` launches this download website, not the Windows desktop app;
the desktop's existing `npm run dev` and Tauri commands are unchanged.

## Pages

One HTML file per page (`index.html`, `tour/`, `connections/`, `download/`, `privacy/`), so
every address works on a plain static host. Each sets `<body data-page>`; `src/App.tsx` maps it
to a page in `src/pages/`. The app pictures (`src/screens.tsx`, `src/screens.css`) are the
desktop app redrawn in HTML at 1180px and scaled to fit; every name in them is made up, and
each is captioned as an illustration. The action list on *What it can do* (`src/data.ts`)
mirrors `backend/src/mavo/action_help.py`: update both together. Fonts (Bricolage Grotesque,
Geist, Geist Mono) are bundled from Fontsource, so the site makes no third-party requests.

Open `http://127.0.0.1:1434`. For checks, use `npm run check --prefix website`;
`npm run preview --prefix website` serves the production output on port 1435.
Production CSP is embedded at build time. `_headers` supplies additional headers on
hosts that support that file; verify the actual host configuration before launch.
No `.env` file is needed or exposed to the client. Local preview binds only to loopback.

## Honest downloads

`src/release.json` intentionally has `asset: null`: no public installer existed when
this site was implemented. The page links to release updates rather than inventing a
working download, a signature, file size, checksum, or security certification.

To enable downloads:

1. Complete the desktop's publisher setup: a real public HTTPS Core gateway, provider
   authorization review, public identity configuration and current privacy notice.
   The reference release build rejects a development loopback gateway.
2. Audit and test the desktop, bundle its Python sidecar, and build the x64 Windows
   installer using Tauri's Windows signing configuration and your own code-signing
   certificate/service. Never commit signing keys, PFX passwords or shared AI keys.
   Follow [Tauri's signing guide](https://v2.tauri.app/distribute/sign/windows/).
3. Verify the installer on a clean Windows machine: install, launch without developer
   tools, model setup, permissions, upgrade, and uninstall. Code signing is not a
   guarantee of no SmartScreen warning or no vulnerabilities.
4. Publish the reviewed, timestamped and signed `Mavo_<version>_x64-setup.exe` asset
   in the matching `v<version>` GitHub release. Publishing the software is a separate
   explicit operator action; this site does not upload or release executables.
5. Run `scripts/prepare-download.ps1` with the installer's exact path and expected
   certificate subject. It verifies Windows trust, publisher, timestamp, size and
   the published GitHub SHA-256 digest before writing public release metadata.
   It refuses unsigned files, draft/mismatched releases, and unchecked links.
6. Rebuild and deploy the site. The button points only to this repository's exact
   versioned GitHub asset. Review access settings before making a private Site public.

```powershell
.\scripts\prepare-download.ps1 -Installer '<path-to-signed-installer>' -ExpectedPublisher '<exact-certificate-subject>'
```

The SHA-256 display identifies bytes; users must still check the Windows signature.
The app's existing `scripts/build.ps1` and `scripts/package-backend.ps1` own packaging;
this website does not create a second runtime or bundle a developer workspace.

## Privacy and deployment

`scripts/sync-public.mjs` copies only the canonical root `PRIVACY.md` into the site
and its public document. A standalone hosted checkout uses that reviewed snapshot.
Re-run the build after policy edits. The page additionally explains its own minimal
hosting/download data flows. A hosted preview may use the host's authentication and
access logs; the site does not claim that hosting is metadata-free.

`.openai/hosting.json` contains the Site identity and static output directory. Source
publication must include only this folder, never the app's `.env`, publisher settings,
databases, browser profiles, credentials, `.build`, or Python runtime. A sanitized
publication checkout can be created under ignored `.build` to keep Site Git state
separate from the desktop repository.
