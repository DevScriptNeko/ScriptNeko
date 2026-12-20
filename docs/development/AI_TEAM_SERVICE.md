# AI team service boundary

`services/ai_team.py` owns durable proposal workflows. `domain/ai_team.py` owns
strict settings, identifiers, byte limits and the deterministic QA projection.
`adapters/persistence/ai_team.py` extends the canonical edit unit of work; its
projects, edits, tasks and team repositories use the same SQLite connection.
Migration V50 creates the proposal tables without modifying translation jobs.

## Authority and operation receipts

Configuration and paid execution require a currently active administrator.
Authenticated project members can read, submit external proposals, create
ordinary tasks and decide proposals. Capability links do not grant this module.
Accepting a proposal invokes `EditService.apply_in_work` with surface `review`;
the editor's role, lock and exact revision checks remain authoritative. Accepted
output receives status `translated`; it does not become approved automatically.

Browser and MCP adapters must authenticate before decoding request bodies and
must supply the actor themselves. The browser is the only adapter that exposes
`decide`. MCP can submit proposals under its explicit write grant, using the
existing guarded writer; it does not obtain human approval by calling a tool.
Host source metadata is separate from command JSON and cannot select an actor.

Commands carry `operation_id`. Receipts are scoped to the actor and bind the
complete command fingerprint. Repeating an identical command returns its saved
result; reusing an ID with different content fails. Authority is rechecked before
replaying. Configure/start preparation occurs before the writer; publication
compares the exact captured project metadata and selected entry snapshots.

## Worker lifecycle

The host dispatcher executes the enabled model roles once in fixed order:
translator, proofreader, lore, coordinator. The optional coordinator model
reviews bounded earlier-stage evidence and produces final proposals, using
the same strict protocol and paid-call boundary. It cannot schedule tools,
alter permissions or create an autonomous call loop. QA runs without a model.
The `max_rounds` setting limits
explicit retries of a failed role; it is not an autonomous conversation loop.

1. `claim(owner)` reserves a provider call and writes a `dispatching` attempt.
2. `capture_request` stores the exact system and user messages before dispatch.
3. The provider executes outside the database transaction.
4. `capture_response` stores the raw response and reported token usage.
5. `complete_attempt` validates the exact entry set and creates proposals.

The initiating account, team configuration, project context clock and every
entry's source, document, revision and lock are checked before dispatch and after
the paid call. Late conflicts preserve the saved exchange but never overwrite
the editor. Pausing waits for the current call; cancelling preserves its exchange
without publishing proposals. `recover(interrupted=True)` is called once during
startup after exclusive installation ownership; ordinary recovery only expires
stale leases. Dispatches without a saved response become `uncertain`, without an
automatic second charge. A saved `received` response is reclaimed and parsed
locally using the same attempt, without reserving or making another paid call.
Explicit resume requires `confirm_retry` for uncertain/failed attempts and for a
paused dispatch whose provider response remains unknown.

The SDK can cancel cooperatively. An already dispatched HTTP call might still be
billed before cancellation is observed. This is why durable response evidence
and explicit uncertain retries are necessary.

## Bounds and honest budget reporting

- At most 50 explicitly selected entries per run; no automatic project expansion.
- Each dialogue/proposal is limited to 32,000 characters; rationale to 8,000.
- Frozen input and each exact request/response have a 512 KiB UTF-8 boundary.
- `max_calls` is a hard 1–20 limit, reserved before dispatch.
- `max_rounds` is a hard 1–3 failed-stage retry limit.
- Reported tokens accumulate after response. Zero means unknown usage and sets
  `usage_known=false`; token budget is a threshold for subsequent stages, not a
  guaranteed upper bound on billed tokens or currency.
- Twenty pending runs per installation and three per project, including external
  proposals awaiting review. Internal execution also allows one run per document.
- Retained logical payload is bounded to 512 MiB per project and 2 GiB per
  installation. Admission reserves remaining provider request/response/result
  payload and proposal space before calls. Existing bytes are counted in UTF-8;
  received recovery is also reserved. History has no lifetime run-count limit
  and is never silently deleted. Import/storage adapters remain responsible for
  their own installation storage limits.

The preset names are `fast_translation`, `review_existing` and
`full_localization`. The default is a disabled `review_existing` configuration.
Settings contain no API keys. Provider plans retain only non-secret settings,
model, implementation hash and version; current credentials are resolved by the
provider adapter immediately before a call.

## Forum, human decisions and portability

`task` commits a durable intent, then uses canonical `Tasks.mutate`, then records
the task origin. An interrupted response can be retried without duplicating the
task because Tasks replays the host-owned operation ID derived from the durable
intent. The browser operation ID remains in the team's own receipt namespace;
it cannot collide with an unrelated existing forum command. Origin metadata shows
the AI role/provider/model separately from the initiating human. No artificial
login accounts or passwords are created.

Acceptance saves the editor change, proposal decision and command receipt in
one transaction, then publishes the existing outbox. Stale proposals cannot be
force-rebased over newer human edits. A stale proposal can still be rejected.
Unknown game grammar is not certified by generic regex QA: token/newline checks
are conservative diagnostics, while existing format adapters remain responsible
for valid game file rendering.

The project package explicitly preserves settings, runs, proposals, attempts and
task origin metadata. Account attribution remains portable historical identity.
Queues, leases, command receipts, secrets and pending task intents are not
portable execution authority. Imported runs are inert and imported settings
disabled; import cannot start provider calls.
