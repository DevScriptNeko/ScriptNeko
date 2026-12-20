# Dialogue tags

Dialogue labels are project data. They do not represent syntax tokens in the source, translation workflow status, or glossary terms. In the editor footer, **Tags** sits immediately before **Task** and shows the selected dialogue's label count. Its menu contains **Add / edit tags**, **Browse tags**, current label chips, and the separate formatting-tag highlight preference. The selector and searchable, paginated catalogue retain their existing commands and permissions. The menu uses a native top-layer popover, supports touch, keyboard navigation, Escape and dismissal outside; it cannot trigger the editor's previous/next shortcuts while open. Guest links retain only the formatting highlight preference.

## Authority and commands

The selected dialogue's assigned labels appear as compact badges in its speaker/key header, independently of the action menu. They reuse the same validated state and refresh after assignment or a realtime notification. Navigation clears the badges before reading the next entry, and generations prevent late results from exposing another dialogue's labels. An empty label set hides the row; guest links do not render it. Badge text remains literal, and its tooltip provides the full name when the compact display truncates it.

Only active authenticated project members can read tags. Translators, proofreaders, editors and administrators can create and rename labels and assign them to unlocked dialogues. Guest links do not grant catalogue access. Every command rechecks current account, project and dialogue ownership inside the same writer transaction.

`dialogue_tags` stores a UUID, Unicode display name and its NFKC/case-folded unique project key. The six supported colors are safe CSS hexadecimal literals. Names are limited to 80 characters; a project can have at most 2,000 labels and a dialogue at most 20. `%`, `_` and SQL quotes in search input are literal text. Name search uses a normalized prefix; dialogue preview search uses a Unicode case-insensitive substring.

Assignment revisions are independent of translation revisions. Changing labels cannot mark a translation approved, replace its text, advance the translation revision, or create translation-memory entries. `expected_revision` is the revision returned by the **tags** read, not the entry's translation revision. A stale assignment is rejected rather than silently overwriting another member's work.

Each mutation supplies a new 32-digit hexadecimal `operation_id`. Repeating the same command with that ID returns its committed receipt; reusing the ID for different fields is rejected. Replays still require current project authority. A confirmed command remains recoverable after the dialogue is subsequently locked. The browser keeps uncertain commands in its existing account/project-scoped storage and only retries them on an explicit click.

The host binds provenance to `browser`, `mcp` or `ai`; clients cannot choose an actor or origin in the JSON body. AI suggestions use `ai` only after the human applies them. No artificial AI accounts are created. Assignment history records the before/after tag graph, actor, origin and independent revision.

## HTTP contract

All routes are beneath `/api/v1/projects/{project_id}` and use the existing authenticated cookie/CSRF/Origin policy. Maximum command body is 16 KiB; unknown or repeated query parameters are rejected.

| Method and path | Purpose |
| --- | --- |
| `GET /dialogue-tags?q=&limit=100&offset=0` | Catalogue with per-tag dialogue counts and edit capability |
| `POST /dialogue-tags` | Create `{name,color,operation_id}` |
| `PATCH /dialogue-tags/{tag_id}` | Rename/recolor `{name,color,expected_revision,operation_id}` |
| `GET /documents/{document_id}/entries/{entry_id}/tags` | `{success,revision,entry_revision,tags,can_edit}` |
| `PUT /documents/{document_id}/entries/{entry_id}/tags` | Replace label set `{tag_ids,expected_revision,operation_id}` |
| `GET /dialogue-tags/{tag_id}/entries?q=&limit=50&offset=0` | Project-bound tagged dialogue previews |

Preview text is bounded to 500 characters per field; `source_truncated` and `target_truncated` indicate excerpts. Selecting a result opens the canonical document and entry, where the full text loads through the existing editor service. Responses omit IP addresses and host storage paths.

## Transfer and extension points

Schema migration V51 introduces the catalogue, entry-state revision, associations, history and receipts. Project ZIP exports include the four content tables and preserve historical human author labels through the existing portable participant system. UUID tag IDs, entry/document references, and structured before/after label lists are explicitly remapped at import. Mutation receipts are local authority and are excluded. Source-schema V50 archives normalize to an empty label graph.

`DialogueTags(work_factory, changed=...)` is the canonical service for HTTP, MCP and explicitly accepted AI suggestions. The service accepts an account ID or `Actor` with an authenticated account, and allows a guarded unit of work for OAuth write rechecks. Provider/network calls must never occur inside its transaction. The compact browser client is `ScriptNekoDialogueTags.create(ports)`; its selected-entry reads use generations so a late response cannot overwrite another dialogue's label bar.

AI suggestion acceptance also binds the host's frozen evidence revision through the internal `expected_entry_revision` keyword. The same writer checks that text revision before a new assignment, preventing labels based on outdated AI evidence. This is additional evidence validation; public manual HTTP JSON remains the independent tag-assignment contract. External MCP assignment additionally requires the text revision described below. The frozen evidence value is part of the operation fingerprint, and a confirmed receipt remains recoverable after later text changes.

MCP exposes `list_dialogue_tags`, `get_dialogue_tags`, `get_tagged_dialogues`, `create_dialogue_tag` and `assign_dialogue_tags`. Reads require `scriptneko:read`; commands require both read and explicit write consent for the current project. Tagged-dialogue search returns paginated previews and explicit text-truncation flags; it defaults to 20 rows and bounds serialized output to the existing MCP response limit. Creation and assignment use the canonical service with an OAuth-guarded writer, rechecking grant/account/project authority immediately before commit. `assign_dialogue_tags` replaces the set and is advertised as destructive metadata mutation: clients must retain desired existing labels and supply both the **tag** revision and `expected_entry_revision` from the read's `entry_revision`. This prevents external AI from applying labels based on text that changed since its evidence read. It cannot edit translation text or workflow status.

Focused tests use temporary databases and fake network results. They cover project/document isolation, SQL-shaped literal input, locks, independent revisions, current authority, exact replay, uncertain responses, strict graph import and historical provenance. They do not call providers or change live projects.
