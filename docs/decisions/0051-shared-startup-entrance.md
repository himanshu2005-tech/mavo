# Shared startup entrance

Status: accepted

## Cause

SessionGate, OnboardingGate and Home each mounted a fresh GlassBackdrop and
restarted its drawing. Panel fades also began before the drawing completed,
including nested panes. Switching gates could therefore show the same line
forming twice while several material layers appeared over it.

## Decision

Use one in-memory, monotonic presentation clock for the current application
window. A gate replacement resumes at its elapsed position with negative CSS
animation delay. Unmount/StrictMode effect cleanup clears local listeners and
attributes but does not reset or complete the shared clock. Natural completion,
intentional interaction, hidden state, Off/Solid and accessibility cancellation
finish it permanently for that window. No account data or localStorage is used.

Workspace order is line, header, rail/connections, main/map, then composer/chat
dock. Each panel occupies one non-overlapping opacity slot. Quick is 2.2 seconds
of drawing plus four 160ms slots; Calm is 3 seconds plus four 220ms slots.
Settings sheets keep their static background and use only short panel fades;
they do not draw another ribbon over the workspace. Startup/setup errors are
visible without waiting for an entrance. Focus, pointer or keyboard input
reveals everything before normal handlers run: nothing is disabled, made inert
or prevented by presentation timing.

No per-frame React state, geometry randomization, provider calls or task changes
are introduced. Existing material, accessibility and motion preferences win.
Completion waits for the last relevant animation, not just the drawing, with a
finite fallback if CSS is unavailable or the compositor is suspended.

## Verification

`npm run check` includes deterministic clock/timing/policy regressions. Against
isolated Vite on loopback port 1432, run
`backend\.venv\Scripts\python.exe scripts/check-ribbon-entrance.py`.
It samples real CSS frames to verify strict phase ordering, checks typing and
remount non-replay, interaction cancellation, Off/Solid/reduced-motion, static
sheet backgrounds, and delayed real SessionGate -> OnboardingGate -> Home
transitions under StrictMode. Fixtures fence external/backend calls and never
change accounts or Crew. No migration or credentials are needed.
