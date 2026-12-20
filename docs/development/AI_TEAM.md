# AI team

The separate **Translate → AI team** view processes selected dialogues or graphics. Enabled roles work sequentially; the last role decides, and the application automatically saves valid results through canonical services. This view does not alter the existing file-translation queue.

**Graphics → AI team** offers a separate automatic text-detection/image-localization workflow. It shares history and the image-editing queue but has its own role settings and one budget for the entire scope. [Automatic graphic localization](GRAPHICS_AI_WORKFLOW.md) describes its contract, V59 migration, and limits.

## Operation

An administrator enables the team for a project and selects a preset, roles, and available plugin providers. Keys remain in existing provider settings. Each role may select its own public `model` setting.

The **AI coordinator** is an optional fourth model role, disabled by default. Select its provider/model, expand dialogue/graphics instructions, enable the role, and save. In new runs it follows other enabled roles, receives their proposals, reasoning, and detected issues, then produces a final decision/corrections or explicitly skips an uncertain result with a reason. It creates no manual-approval queue. Coordinator calls follow the same limits and cost consent.

- `fast_translation`: a translator prepares the translation.
- `review_existing`: a proofreader checks existing text.
- `full_localization`: translator, proofreader, and terminology/context review.

The user selects a document and up to 50 dialogues, confirms call costs, and starts the team. Existing project languages, prompt, characters, story, and glossary are reused. The view shows selected-run details, reasoning, QA, and exact expandable requests/responses. Clicking a file opens every dialogue selected for that run, including entries without an AI result: keys, characters, originals, translations before execution, and saved results. This list comes from frozen input, not the document's later state. Clicking a row or using arrows opens complete item details; selection survives realtime refresh. One result at a time shows the original, text before the run, AI output, and execution outcome. A related task can be created, but there is no manual-approval queue.

Runs refresh after `ai_team_changed` from the shared authorized project connection. Transport forwards it as `ai-team:changed` on `window`; the controller coalesces signals for 400 ms and reads current HTTP state. An open active-work view additionally checks every 60 seconds with a working connection and every five seconds without one. Hidden tabs do not read runs; returning resumes reads.

**Show example runs** is only for interface evaluation. Preview starts only after an administrator clicks it. Empty history remains empty after refresh/reopening. It reads at most the first 12 dialogues from three current-project files, selecting up to three per file and preferring translated entries. Filenames, keys, characters, originals, and translations are real. Eight scenarios, dates, statuses, and call/token counters are simulated; proposals contain existing translations without claiming model review. No AI executes and no history/project changes are saved. Writes/control remain blocked even for forced events. Missing dialogues or denied access do not generate fictional texts. Returning to history or closing cancels reads; late results cannot reopen preview. Interface-language changes reuse the loaded snapshot without rereading dialogues.

Final `accept` or `revise` saves through EditService. Translators assign `translated`; proofreader/terminology/coordinator assign `edited`, subject to the account's current role. Identical text creates no artificial history or status change. Saving, the final run state, and `execution` are atomic. `accepted_by=NULL` records that no human approved it; permissions/history still belong to the initiating account, with source `ai` or `mcp`. Models do not receive fictional user accounts.

`escalate`, invalid placeholders/format, revision conflicts, locks, or missing permissions skip saving with an explicit reason. Exceeding the budget before the last role fails the run without publishing partial results. Each item uses a savepoint including post-commit notifications; rolled-back actions cannot emit events for nonexistent tasks.

## Execution boundaries

Enabled roles perform one sequential pass. `max_rounds` (1–3) bounds explicit retries of failed stages, not autonomous discussion. `max_calls` (1–20) is reserved before network access. `token_budget` (0–1 000 000; zero disables the threshold) stops later stages once reported usage reaches it. `usage_known=false` means incomplete provider usage data. The threshold guarantees neither price nor an exact single-call limit.

Queue control and basic QA run locally, including with the coordinator model disabled. The coordinator does not replace permission/budget checks. QA checks known placeholders, tags, empty text, and unchanged text. It does not replace game tests, engine grammars, or spelling dictionaries. Models do not determine permissions, tools, or state transitions.

One worker permits at most 20 waiting internal runs per installation, three per project, and one internal run per document. History is paginated; data limits are 512 MiB per project and 2 GiB per installation. Admission also reserves room for active runs' responses, results, and proposals. History is not automatically deleted. Input snapshots and individual exchanges are limited to 512 KiB UTF-8; HTTP bodies to 1 MiB.

Model calls always run outside SQLite transactions. Attempts/requests are persisted before dispatch; raw responses/tokens before parsing. After restart, a received response is parsed locally without another call. An unacknowledged dispatch becomes `uncertain` and requires explicit retry consent, including paused attempts that may already have reached the provider.

Plans freeze public settings, model, provider version, and implementation hash. Secrets are loaded only at execution. Changed context, revisions, locks, providers, or permissions prevent publication. Plugins execute in read-only scope. Current authorization is also checked when replaying operation acknowledgements. Uncertain replies retry the identical command with the same `operation_id`; changed payloads under that ID conflict.

V57 extends canonical configuration to four roles. Existing projects receive a disabled coordinator; accepted runs retain their frozen order/plan. Migration adds no calls to old runs and does not rewrite raw exchanges. The current API requires the full role model; importing pre-V57 archives explicitly converts the structure according to source version.

## Code ownership

| Layer | Code | Responsibility |
|---|---|---|
| Domain | `domain/ai_team.py`, `ai_team_protocol.py` | Limits, settings, QA, protocol |
| Service | `services/ai_team.py` | ACL, snapshots, states, leases, proposals, decisions |
| SQLite | `adapters/persistence/ai_team.py`, `ai_team_schema.py` | V50, shared EditUnitOfWork |
| Models | `adapters/ai_team_provider.py` | PluginManager and TranslationRequest |
| Worker | `adapters/ai_team_runner.py` | Existing Runtime.executor and supervisor |
| HTTP | `adapters/http/ai_team.py` | Session, ACL before body, CSRF, limits |
| MCP | `services/mcp_ai_team.py` | Briefs, reads, guarded proposals |
| UI | `static/ai-team-workspace.js` | View, journal, no automatic paid retries |
| ZIP | `project_packages/ai_team.py` | Validation and explicit historical-graph remapping |

`_ai_team` configuration belongs to project metadata. Its tables hold runs, attempts, proposals, operations, and related-task provenance. Existing services retain exclusive responsibility for dialogues/tasks.

## HTTP and MCP

Specification: [ai-team.openapi.json](../../schemas/ai-team.openapi.json). Prefix: `/api/v1/projects/{project_id}/ai-team`.

HTTP run details return required `entries`, at most 50, containing only `id`, `unit_id`, `speaker`, `source_text`, `target_text`, and `revision` at work admission. Available in every state, this field does not depend on proposals and is `[]` for graphic runs. Raw snapshots, context, and provider configuration are not exposed.

| Method | Suffix | Access |
|---|---|---|
| GET / PATCH | `/config` | Member / administrator |
| GET / POST | `/runs` | Member / administrator with `confirm_cost=true` |
| GET | `/runs/{run_id}` | Member |
| POST | `/runs/{run_id}/control` | Administrator, revision, explicit retry |
| POST | `/proposals/{proposal_id}/task` | Member; canonical Tasks |

These are not guest-link operations. Mutations require CSRF and an operation ID. Account/project authorization and administrator roles for cost/configuration/control commands are checked before decoding. Selectors use IDs without folder aliases.

Realtime `ai_team_changed` is a post-commit hint with project/run IDs. Clients coalesce events and read canonical state. Hidden modules do not poll; active runs have bounded disconnected fallback.

MCP `get_ai_team_brief`, `list_ai_team_runs`, and `get_ai_team_run` require read scope. `submit_ai_team_decisions` additionally requires explicit write scope and project consent. It accepts final decisions and saves valid results. OAuth is revalidated in the same transaction as changes and when replaying a completed operation's acknowledgement. Snapshot reads/image decoding run outside the writer; writes/replay use a guarded writer. Clients supply neither author nor source; only the client's host name is stored. Full MCP exchanges are paginated by field (`system`, `user`, `response`), `text_offset`, and `text_limit`, up to 16 000 characters; tool output is capped at 256 KiB. Team MCP tools do not start paid calls. Existing direct MCP writes retain their own contracts/write consent.

## Export and extension

Full ZIPs carry configuration, runs, attempts, proposals, and task provenance. Import disables the team, sets runs to `imported`, and pending proposals to `superseded`. IDs/historical authors are remapped. Raw sent/received texts remain exchange evidence. Secrets, leases, receipts, incomplete intents, and active execution authority do not transfer to another installation. `execution` carries decision, role, outcome, reason, historical operation identifier, and typed resource references. Resource IDs are remapped; deleted resources become explicit `NULL`. V58 requires this field; older imports receive `NULL` without fabricated decisions. Previously accepted results are not applied again. See [Project packages](PROJECT_PACKAGES.md).

A new provider implements the existing plugin contract instead of adding team transport. A new role requires domain rules, migration CHECKs, protocol, OpenAPI/MCP, UI/locales, export codec, and tests. Model output remains untrusted text.

`test_ai_team*`, `test_mcp_ai_team`, and browser tests use synthetic projects, fake providers, and test OAuth. They require no real keys, costs, or edits to Island translations.

## Graphics and role instructions (V56)

`kind: "dialogues" | "graphics"` is a required scope distinction. Dialogues accept `document_id` and `entry_ids`; graphics accept `graphic_ids`, up to five. Graphics receive no substitute document ID. Both scopes share claim, lease, attempt, pause/cancel/recovery, and call limits. MCP `get_ai_team_brief` and `submit_ai_team_decisions` also require `kind`.

Each role has editable `prompts.dialogues` and `prompts.graphics`. English defaults address meaning/typography (translator), spelling/style/layout/readability (proofreader), and terminology/world context (lore). The host imposes strict JSON; role instructions and text inside an image cannot change it. Models and vision capability come only from active plugin registrations. Originals/target versions reach models as verified bounded images; technical exchanges retain hashes, indexes, and version identifiers without raw bytes/data URLs.

Graphic selection may include `graphic_uploads: [{graphic_id, upload_id}]` for prepared PNG/JPG versions. These are private validated staging, not published content. Snapshot `prepared_uploads` stores only metadata; `ai_team_graphic_uploads` pins the same buffer to the active run without copying bytes. Staging quotas include pinned files. The team compares the original with the prepared version; the last role may save that version automatically. Consuming staging requires the actual owner and a final-transaction recheck of input binding. Authorized run preview does not authorize consuming someone else's upload. Cancelling an upload invalidates the run before the next model call.

Graphic proposals use separate `ai_team_graphic_proposals`. Acceptance applies canonical `GraphicsActions` plus decision/receipt in one transaction. Snapshots include versions/hashes, location, metadata, tags, comments, and existing-task context. Changing any evidence requires a new proposal. The team may propose comments, tasks, tags, text, existing-version review, or image editing. Permissions are checked per action. Tasks reference existing graphics without duplicate upload.

Graphic runs reserve a conservative token allowance before dispatch: instruction/context UTF-8 bytes, a declared bound per actual image, and response limit. Insufficient budgets stop before paid calls. Received responses replay locally without another reservation/call. Pixel editing is a separate cost. Consent to team stages does not let a model select an extra paid provider; that action ends with `execution.reason=additional_cost` and no new bill. The separate image-editing module retains explicit budgets and job initiation.

## V58 migration

All unfinished pre-V58 runs become `imported`; pending proposals become `superseded`. Leases/private-upload pins are released. Migration calls no models and changes no dialogues/graphics; raw exchanges, frozen plans, tokens, and history are retained. Public acknowledgements receive the current contract shape. The manual `/decision` endpoint and redundant chat channel `/turns/{turn_id}/proposals` were removed. Chat retains one write path: `/apply` with explicit change selection, without unexpectedly publishing all results.

Real active attempts expose presence `resource_kind: "graphics"` and `graphic_ids`; they neither impersonate humans nor lock dialogues. Leases/staging/pins and image-edit jobs are not authority transferred by ZIP. ZIPs retain typed proposals, exchanges, and task provenance; import sets runs to `imported` and pending proposals to `superseded`. It resumes no calls and applies no old decisions.
