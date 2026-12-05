# Crew library and living identities

The 100 catalog presets still use the existing coordinator, permission review, safe setup
test and activation flow. They are not preconnected or automatically granted access.

Library prompts now include the catalog's previously omitted `needs` field, the original
specific work/output, and a category-specific blueprint: work stages, observable verification
and recovery behavior. All 15 template categories have a blueprint. A preset is a starting
point, not a guarantee of a supported integration or correct model output. The coordinator
also receives the prerequisite/outcome/recovery contract for newly requested Crew, not just
library selections. Existing saved Crew are not rewritten by a library update.

The library exposes its requirements and safeguards under a disclosure. Simple responsibilities
remain simple; extra specialists must have a purpose. Model-generated configurations still
pass the current schema, graph, permission and first-run checks before they can execute.

`LivingIdentity` replaces avatar initials with a deterministic pearl/violet ribbon sculpture.
The Crew's canonical ID controls its appearance and cadence; names can change without losing
identity. Actual member seeds shape the sculpture and satellites show real member states.
No fictional agents are added. Individual agent portraits use their own stable member seeds.

Working motion follows `crewIdentityState`/`memberIdentityState`, not a timer that pretends
models are running. Waiting and draft identities are quiet, stopped Crew are desaturated
and still, and attention/completion use distinct marks. Motion respects both application
preferences and the operating system's reduced-motion setting. Shared CSS keyframes avoid
per-agent JavaScript animation loops and SVG blur filters; offscreen library cards use
content visibility. Distinct signatures are regression-tested across 500 example IDs, not
a mathematical promise that arbitrary hashes can never collide.

Design previews (development only): `/preview.html?view=orbs` and
`/preview.html?view=library`. Use real runtime data to verify live activity; preview states
are explicitly fixtures. The changes introduce no provider connections, secrets, migrations
or additional model calls.
