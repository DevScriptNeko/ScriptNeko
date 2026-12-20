# Project facts and confirmed chat edits

The local assistant can read only its current project through a closed host
tool catalogue. Being granted chat access does not grant a translation role,
task management, accounts, configuration, private chat messages, paths, URLs,
arbitrary queries or filesystem access. Each fact read checks the current chat
grant before and after reading and current project membership in the read
transaction. The surrounding assistant service repeats admission policy for
every turn, tool round and review.

| Tool | Accepted parameters | Projection |
| --- | --- | --- |
| `list_documents` | Optional literal `q` ≤ 200 characters and `limit` (1–10) | Current-project imported document IDs, relative file keys and dialogue counts, including empty documents; no file contents. |
| `search_dialogues` | Optional literal `q` ≤ 200 characters, unique `entry_ids` (1–10), `limit` (1–10), canonical status | Dialogue IDs, revision, source and translation ≤ 2,000 characters each, speaker, status, document and relative file identity. Total count and truncation flags. |
| `dialogue_details` | Required positive `entry_id` | One dialogue ≤ 16,000 characters per text; latest ten project comments, five edits, ten linked tasks and attachment metadata with counts. No attachment bytes or storage filename. |
| `list_tasks` | Optional literal `q`, status, `limit` (1–10) | Title, description excerpt ≤ 1,000 characters, status, priority, progress, category, due date, history count, actual reply count and two latest actual replies ≤ 500 characters. |
| `task_details` | Required positive `task_id`; optional `replies_offset` (0–1000) | Description ≤ 8,000 characters, ten actual replies (≤ 1,500 characters each), ten activity items, twenty attachment metadata items. Explicit next reply offset and total counts. |
| `recent_activity` | Optional `limit` (1–10) | Latest dialogue edit and task activity events, separately bounded, optionally filtered to the host's exact UTC period. A sample is never claimed to be a complete aggregate. |

The existing project summary, exact weekly aggregate, glossary, tag catalogue
and tag lookup remain available. There is one read-tool round and at most two
model calls per turn. Attachment metadata contains no content, download URL,
filesystem path or digest. Historical imported author labels use the existing
portable participant projection. SQL identifiers and ordering are frozen host
code; all user and model values are bound parameters. `%`, `_` and SQL-looking
text are literal search terms. SQL `substr` bounds text before fetching.

A navigation answer may refer to an evidence-backed document ID returned by
`list_documents`, including a document with zero dialogues. The host resolves
the current project-owned file key and rechecks read permissions. One newly
completed current answer may navigate automatically; history and replays do not.
See [the typed navigation contract](AI_ASSISTANT.md). Navigation grants no write
authority.

Suggested edits can only reference dialogue identities and exact revisions
present in the saved evidence. Truncated evidence, including NUL-containing
source text, cannot authorize a replacement. The user sees the original,
existing translation, proposed translation and rationale before confirmation.

The explicit `POST .../ai-assistant/turns/{turn_id}/apply` command accepts exactly:

```json
{
  "operation_id": "92b447e5c31c4f3d8a60a84bb594e8fb",
  "proposal_indexes": [0, 1],
  "confirm": true
}
```

Generate a fresh 32-character lowercase hexadecimal UUID for a new command,
and retain it for retries. The zero-based selection must contain 1–10 unique existing suggestions. The
client cannot replace the suggested text, select source edits or impersonate an
AI account. `AiAssistantChanges` requires a current translation role in addition
to the chat grant and calls the canonical `EditService.apply_in_work` using the
actual human actor. Exact current source and translation must still match the
saved evidence; revisions, locks and plugin validators are checked normally.
All selected replacements, translation memory, histories, outbox and assistant
receipt are committed in one SQLite transaction. A single conflict rolls back
all selected changes. Publishing happens only after that commit. An exact retry
returns the durable receipt without duplicate edits, even after a lost HTTP
response; reusing an operation for a different selection is rejected. Existing
tag/proposal review results are preserved under separate keys. Separate confirmed
subsets accumulate their applied indexes and entries in the turn's review state,
while every individual command receipt retains its exact original selection.
An already applied suggestion cannot be submitted as a new command. Chat data and its
operation receipts remain private and outside project export.

Offline checks: `test_ai_assistant_project_tools` verifies literal searches,
project isolation, useful comments/replies/history, bounded pagination,
attachment privacy, text truncation, explicit confirmation, stale sources,
locks, viewer denial and atomic exact replay. `test_provider_host_budget`
verifies actual transport payload limits, total usage including reasoning,
SDK validation, plugin opt-in and absence of hidden Gemini SDK retries. All
provider responses and keys used by these tests are synthetic.
