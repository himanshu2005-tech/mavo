# Internal agent JSON protocol

Mavo keeps its existing execution authorities: CrewRun, TaskRun, BuildTeam, the action
engine, and the durable AgentEnvelope/AgentDelivery outbox. JSON is the transport contract,
not a replacement scheduler or permission system. Normal user chat stays readable.

## Contracts

`backend/src/mavo/agent_protocol.py` defines:

- `AgentContent`: version 1, a concise summary and JSON data, bounded to 256,000
  serialized characters. Durable messages retain their existing sender/recipient IDs,
  task/run correlation, kinds, scopes, timestamps, leases and consumption state.
- `AgentContext`: versioned `mavo.agent-context`, with source-labelled inputs, their
  original character counts and explicit truncation flags. Reports are untrusted data.
  JSON inputs remain objects when within budget; legacy prose/code is a string value.
  An oversized input is an explicitly incomplete string preview, never silently broken
  executable JSON. The existing resource-item fitting logic runs before this boundary.
- `mavo.agent-turn`: escaped textual prompts/invalid response examples inside JSON.
  Existing API message roles remain unchanged. Already-valid JSON bodies remain JSON.
- `TextReply`: temporary build-team replies use `{ "version": 1, "text": "..." }`.
  File blocks, edits and domain plans are string artifacts inside the reply; the existing
  project writer and lead-plan validator remain authoritative.

Persistent workers retain their richer validated `WorkCheckpoint` contract (actions,
strategy, state, summary, questions, evidence and reviewer verdict). Do not replace it
with a generic message that lets a model invent executable fields. Repair instructions
are JSON with the current durable strategy and a bounded correction request.
New persistent-worker file writes include escaped source in `project.write`'s `content`
argument; file fences outside JSON are accepted only by the legacy response adapter.
Think-only TaskRunner helpers also request `TextReply` and expose only its text in the UI.

## Routing and compatibility

TaskRunner uses the same JSON dependency-input formatter for persistent workers and
temporary teams. Cross-Crew pipeline handoffs keep their existing result display field
and now carry structured content alongside it. Completed task messages retain bounded
structured results instead of only a short summary.

Existing saved handoffs, prose build replies, file blocks and domain-plan JSON remain
readable through compatibility adapters. New build requests ask for JSON-only responses;
old plain responses are normalized at the application boundary, not treated as grants.
Malformed JSON wrappers fail explicitly. Legacy durable envelope retries preserve their
IDs and delivery state; incompatible reuse of an idempotency key still fails closed.
There is no database migration or live user-data rewrite.

## Safety and failure behavior

Permission/provenance checks still happen before publication and before tool execution.
Source content, even syntactically valid JSON, cannot grant capabilities, rewrite system
rules, or authorize actions. Sender/recipient and source scopes live outside model-written
data. Shared artifacts remain subject to sender and recipient read policies.

A malformed worker continuation gets one in-call repair within the existing budget.
If that also fails, `AgentProtocolError` follows the existing bounded failure/retry path;
it is not a permission error and does not execute the rejected action batch. Committed
receipts remain intact. A successful browser read is still not proof of a complete job
search: coverage, source validation, outcome verification and pagination remain required.

JSON does not guarantee model correctness or eliminate dynamic-site/login/CAPTCHA issues.
This change does not claim live verification of a private placements portal. Automated
tests use isolated SQLite databases, fake models and browser fixtures, without credits or
changes to connected accounts.
