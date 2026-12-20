# Private project assistant

Enable **Global settings → Translation → AI chat**. The assistant icon appears
beside human chat in the project editor for administrators and explicitly
authorized project members. The switch is
independent of MCP: MCP exposes an authenticated connector to an external AI
client; the internal chat performs inference through enabled provider plugins
and their configured API keys. No second provider transport is implemented.

Cost approval lasts for the current validated login session, after the first
successfully admitted message. Each message permits at most two provider calls. Durable token and
call budgets apply to the installation, account and member's project grant.
New defaults allow 10,000,000 tokens and 2,000 calls per installation per UTC
day, and 100,000,000 tokens per UTC month. Accounts and new member grants
default to 1,000,000 tokens and 200 calls per UTC day, and 10,000,000 tokens per
UTC month; the per-response default remains 2,048 tokens. Existing saved quotas,
membership grants and usage ledgers are preserved. An administrator can change
the global caps or set lower individual member caps in **Project settings → Team
and roles**. These are application budgets, not a reading of the provider's
monetary balance. API credentials are resolved at dispatch and never copied into chat
snapshots, browser responses or project packages. Public provider settings,
model and implementation identity are frozen. Disabling or changing a provider
invalidates publication of its in-flight output.

## Read tools and evidence

The editor sends an optional exact `selected_dialogue` identity containing only
`document_id` and `entry_id`. The server checks project/document membership and
current dialogue access, then loads bounded canonical saved text, revision and
discussion into a separate `selected_dialogue` fact before the first model call.
Editor draft text is never accepted as canonical evidence. A later
`dialogue_details` tool read cannot replace the selected snapshot. Without a
selected identity, project totals do not identify the user's current passage.

The host permits only these read tools:

| Tool | Evidence |
| --- | --- |
| `list_documents` | Up to ten imported project documents found by literal file key text, with canonical IDs and dialogue counts, including empty files. |
| `recent_dialogues` | Up to ten dialogues, ordered by most recent modification. Canonical document/entry identities, source, target and revisions. |
| `weekly_progress` | Edit events, distinct edited dialogues, initially empty translations filled and status-change events during a validated half-open UTC period. |
| `project_summary` | Present totals, separately identified from changes during a period. |
| `glossary` | Up to one hundred terms from the project's current language pair. |
| `tag_catalog` | Up to one hundred existing project tags. |
| `query_tagged_entries` | Up to ten entries assigned an existing project tag; truncated excerpts are explicitly marked. |
| `search_dialogues` | Up to ten matching dialogues by text, exact entry identities or translation status. |
| `dialogue_details` | One complete dialogue, its current revision, recent history and linked tasks. |
| `list_tasks` | Up to ten matching tasks, descriptions, latest replies and activity counts. |
| `task_details` | Task description, ten paginated replies, activity and attachment metadata. |
| `recent_activity` | Recent project edits and task activity in the requested period. |
| `list_graphics` | Up to ten assets with source/localized text, tags and immutable version identities, when Graphics is enabled. |
| `graphic_details` | One asset with bounded version/comment pages and exact source/localization revisions. |
| `graphic_upload_details` | A verified PNG/JPG staging identity, digest and expiry bound to the requesting account and project. |
| `graphic_tag_catalog` | Ten matching graphic tags, also available before the first graphic is imported. |
| `graphic_image_edit_configuration` | Image editor providers and declared models supplied by enabled plugins. |
| `list_graphic_image_edits` | Ten private image editing jobs and their durable states. |
| `get_graphic_image_edit` | One private image editing job, usage and generated output metadata. |

There is one optional tool round. A first model response can request approved
tools; the second response must finish with a typed answer. Arbitrary SQL,
paths, remote HTTP requests and other tool names are rejected. Project text and
model responses are untrusted data. The browser renders both as literal text.

An answer may include one optional `navigation` target, or `null`, for a
dialogue, document, graphic, task or permitted project module. Entity identities
must come from supplied evidence. The host resolves the descriptor to the
current project and canonical document file key; model URLs and paths are not
accepted. Before automatic navigation, the owner-scoped
`GET /api/v1/projects/<project_id>/ai-assistant/turns/<turn_id>/navigation`
rechecks current module access, entity ownership and permissions. The client
opens a newly completed, locally initiated turn once; history reads and chat
reopening do not replay navigation. This read action grants no write authority;
suggested mutations retain their explicit approval flow.

A plain read-only model answer may contain only `type: "answer"` and `text`.
Each missing `proposals` or `tag_suggestions` array is normalized locally to
`[]`, including when another collection contains suggestions. An absent array
means no suggestions of that kind; every supplied collection still requires
its strict type and evidence checks.
Explicit malformed collections, unknown fields, Markdown fences and final-call
tool requests remain invalid. The exact provider reply is preserved in its
private exchange; the public turn always exposes canonical suggestion arrays.
This normalization performs no extra model call or retry.

Assistant requests use the provider's JSON object mode when supported by the
plugin. OpenAI and DeepSeek enable it only for the assistant surface; ordinary
translation keeps its canonical line format. Final calls append a host system
instruction that the read round is finished and exactly one answer object must
use the supplied facts without requesting more tools. JSON mode does not replace
strict decoding: concatenated objects and final-call tool requests remain invalid.
The bounded user payload also declares `output_format: "JSON object"`, so the
actual provider input carries the JSON instruction on first and final calls,
including attached-image requests. Request capture and token reservations include
this host metadata.

The weekly shortcut computes Monday midnight in the user's browser timezone and
sends its exact UTC instant and current UTC time. The service accepts only
explicit UTC periods of at most eight days and queries canonical edit history.
Events do not imply that the same number of dialogues is currently translated:
one dialogue can have several edits or become empty again. Missing periods are
reported as unavailable rather than inferred from total project progress.

## Suggestions and human approval

Model output can suggest translations or tags for identities and revisions in
the host's supplied evidence. Unknown identities, invented tags, duplicate
entries and mismatched revisions invalidate the response. Translation proposals
cannot be based on truncated excerpts. Suggested tag additions must retain all
existing tags; removing tags remains an explicit action in the dialogue editor.

**Create review proposals** creates proposals in the existing AI Team workflow.
It does not change dialogue text. Its human initiator and `ai_assistant` source
plus public provider/model provenance are retained. Existing approval checks
still enforce source, revision, editing role and lock.

**Apply selected dialogue changes** shows the current and suggested translation
and requires a separate human confirmation. Only accounts with the applicable
editing role can use it. All selected entries are validated and saved in one
canonical edit transaction; a changed revision or another user's lock rejects
the whole selection. Lost acknowledgements replay the same operation, never
another edit. The model cannot write independently or grant itself permission.

**Approve selected graphics actions** displays concrete metadata, localized text,
comments, linked tasks, tags, version reviews, archive decisions and prepared
uploads. `graphics_actions` is the single model protocol: each item has a
canonical action name, strictly typed arguments and a rationale. Actor, project
and operation identities remain host owned. All selected actions share one
writer with their approval receipt. The complete frozen snapshot includes
comment, catalogue, task-link and version state, including digests beyond the
visible previews. Any concurrent change rejects the entire bundle. Preparing
staged bytes or an image editor plan happens before the writer; paid inference
never runs inside it.

Pixel edits use `request_graphic_image_edit` with a provider/model declared by
an enabled image editor plugin. The human must separately approve image costs.
Queueing a durable image job can be atomic with approved metadata; its exact
source and final approved context are sealed before commit. Members need both
`graphics_editor` and the separate `graphics_ai` role; a chat grant alone does
not authorize paid pixel edits. Administrators retain access. A ready generated
result appears as a private preview and requires a second human confirmation
before it becomes a new localized version. The original remains unchanged.
Unknown provider outcomes retain their reservation and are never automatically
retried. Private jobs not belonging to the turn cannot be applied through that
turn's endpoint.

**Prepare PNG/JPG for AI** stages one verified image through the canonical upload
service, bound to the current account, project and expiry. The browser sends
only its identity in the next chat message; bytes, filesystem paths and remote
URLs cannot become model write parameters. Publishing the prepared upload is a
separate human action. Unused staged images expire. Historical text-only graphics
suggestions are migrated to the canonical action shape; missing broad snapshots
retire their unapplied actions instead of silently rebasing them.

Explicit selected-version image analysis uses declared SDK vision capabilities
and additional token reservations. Metadata or localized text actions never
change pixels. Details and extension contracts: [Graphics AI](GRAPHICS_AI.md).

**Apply suggested tags** is a distinct human command. It invokes canonical tag
assignment with the complete desired tag set and independent tag revision. An
additional host-owned dialogue revision guard ensures that AI suggestions are
still based on the current text when the assignment writer commits.
Partial batches report per-entry conflicts without forcing an overwrite.
Durable deterministic suboperations prevent duplicate writes after a lost
acknowledgement. The model cannot approve or publish its own suggestions.

## Persistence, cancellation and privacy

Preparing an exchange is local work and does not increment `calls_used`.
Request capture, budget reservation, request journaling and the admitted call
counter share one transaction immediately before provider transport. A token
or call refusal before this commit records zero additional calls, keeps prior
known usage, and creates no token charge. After admission, uncertain provider
outcomes retain their conservative reservation and are never automatically
repeated. Received replies are still recovered locally without another call.

Failures distinguish `budget_calls`, `budget_tokens`, `budget_request` (one
reserved request exceeds a configured token ceiling), `call_limit` (two calls
per turn), `history_limit`, `context_too_large` and `output_limit_changed`.
Legacy `budget` remains a generic fallback. Shared image/team ledger users retain
their existing generic budget error contract; detailed classification is opted
into by private chat only. Admission checks and conservative UTF-8 input
reservations remain in force.

Conversation history is private to its initiating account, including when
another administrator has access to the same project. Reads and writes require
a current active administrator or an active project member with the separate
`allow_ai_chat` grant. Access is checked again for each read, provider dispatch
and canonical mutation; revocation invalidates the session's next action.
Human direct messages,
context and exchanges are excluded from project ZIP exports and support
diagnostics. Explicitly published review proposals become project content and
are portable with inert imported runs.

The server admits at most one active turn per account and twenty globally.
Limits are: 4,000 message characters, 192 KiB UTF-8 context, six previous message
pairs within 32 KiB, 384 KiB request, 256 KiB provider response and two calls.
Admission reserves 2 MiB per active turn; stored history including exchanges is
bounded by 64 MiB/account and 512 MiB/installation. Accounts retain at most 500
turns and 20,000 command receipts. **Clear private conversation** erases only
that account's project text/exchanges after confirmation; active turns must be
cancelled first. Minimal command fingerprints and identity tombstones remain so
an erased operation cannot become another paid request.

Calls run in an application-owned executor. A dispatch reservation is durable
before any network call, and the exact response/usage is durable before parsing.
Cancellation cannot undo a provider request already sent. The global disable
callback cancels queued/running turns and discards their later output.

Every provider call atomically reserves bounded input and output tokens before
dispatch. Unknown billing outcomes retain reservations, even after restart or
history erasure. Migration of earlier unbounded or erased exchanges records an
explicit unresolved usage barrier rather than inventing a token total. Such
usage blocks new paid requests pending reconciliation. Only plugins declaring
and enforcing SDK 2.6's output token limit can serve this chat.

At restart, already received responses are parsed locally. A cached first tool
response can authorize the remaining second call under the original two-call
approval; the first call is never repeated. A dispatched exchange without a
durably received answer becomes `uncertain`; no automatic retry is made. The
user must cancel it and check provider billing before starting a new message.
An interrupted local preparation with no admitted request resumes using the
same exchange identity, without an additional call or token charge. A prepared
second exchange still requires a final answer and cannot open another tool round.
The client keeps a scoped session-storage journal for a lost HTTP response and
replays the identical operation only when the user explicitly chooses to do so.

## Extension boundaries and validation

`ProviderSnapshots` discovers installed enabled translation providers; agent
roles are workflow functions, while provider/model choices are plugin metadata.
The assistant uses `PluginManager.generate` and a read-only SDK invocation on
surface `ai_assistant`. Existing translation jobs, AI Team orchestration, human
chat and canonical edit mechanisms retain ownership of their own workflows.

- Protocol: `domain/ai_assistant.py`.
- Use cases: `services/ai_assistant.py`; no SQL or provider transport.
- Storage: `adapters/persistence/ai_assistant.py` and migration V52.
- Inference/lifetime: `adapters/ai_assistant_provider.py`, `ai_assistant_runner.py`.
- HTTP schema: `schemas/ai-assistant.openapi.json`.
- Browser boundary: `docs/ai-assistant.d.ts` and `static/ai-assistant.js`.

### Private prompt buttons

The assistant's collapsed **AI chat options** contains the provider/model fields
and a manager for personal prompt buttons. The two built-in project actions use
the same Edit/Delete controls; removals persist across reloads. A personal button stores a name (up to 60 characters)
and a message (up to 4,000 characters); at most 40 custom buttons are retained in addition to the two optional defaults.

Buttons live in browser `localStorage`, under the rendered installation and
account identity from `ScriptNekoBrowserScope.account`. They are shared between
that account's projects in this browser, are not synced to the server and are not
included in project exports. A different account or installation uses a different
key. Storage changes refresh open assistants in other tabs. Corrupt or unavailable
storage produces an inline error rather than silently replacing the saved data.

Clicking a button only fills the draft message. It preserves cost approval
already granted for the current login; it does not grant fresh approval,
invoke a provider, grant access or apply changes. The existing cost,
budget, admission, permissions and approval paths remain authoritative. Provider
and model choices are still initialized from the global AI chat defaults.

Preferences use schema v2 in the existing scoped key. Reads support old v1 custom
buttons without rewriting storage; the next explicit edit migrates them intact.
Built-in removals are tombstones rather than being reinserted on render. Renaming
a built-in keeps its exact host context; changing its message converts it into an
ordinary prompt without an implicit recent-dialogues or weekly-progress command.

The paperclip only prepares PNG/JPEG files for the existing graphic action flow;
it is not a general-purpose attachment upload. The file type/32 MiB limits,
server-side validation and graphic editing permission checks remain in place.

See [access and budgets](AI_ASSISTANT_ACCESS_AND_BUDGETS.md),
[project tools and confirmed changes](AI_ASSISTANT_PROJECT_TOOLS.md), and
[AI presence and offline demonstrations](AI_TEAM_PRESENCE_DEMO.md).

Focused tests use synthetic providers and disposable data only. Run
`python -m unittest test_ai_assistant test_ai_assistant_http test_ai_assistant_provider test_ai_assistant_transfer`,
`node --test tests/test_ai_assistant_client.cjs`, and
`playwright test --config tests/playwright.ai-assistant.config.cjs` with the normal
repository test environment. No test needs a real provider key or paid call.
