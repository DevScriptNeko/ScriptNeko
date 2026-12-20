# AI chat permissions and token budgets

AI chat uses the independent global feature switch. Access defaults to the current active administrator. Other accounts require a current project membership and the explicit **AI chat** checkbox in that membership's permissions. Granting AI chat does not grant a translation or editor role. Membership removal revokes chat; granting membership again leaves the checkbox off. Grants are local installation security configuration, so importing a project does not copy them.

The canonical member resource owns the permission. `GET /api/v1/projects/{project_id}/members` returns `allow_ai_chat`, `ai_chat_revision` and `ai_chat_limits` with the member. An administrator changes it with `PATCH /api/v1/projects/{project_id}/members/{user_id}/ai-chat` and a complete command:

```json
{
  "operation_id": "32-character lowercase hexadecimal operation ID",
  "revision": 0,
  "allow_ai_chat": true,
  "limits": {"daily_tokens": 100000, "daily_calls": 20, "monthly_tokens": 1000000}
}
```

Commands use a revision check and durable receipt. Replaying the exact operation returns its original receipt and never re-enables a subsequently revoked permission. The revision clock survives membership deletion/regrant. Current authorization precedes request body parsing; write bodies are limited to 16 KiB. No extra account roles or parallel access list exist.

Authorization is repeated during turn admission, each context/tool read, worker claim, each paid call, response publication and human review/apply. SDK host operations check the invocation cancellation guard, which checks the current grant again. Conversation rows and exchanges remain private to their account and project; an administrator cannot browse another member's conversation through the assistant API.

## Limits

Global `AI_CHAT_LIMITS` has seven required integer fields:

| Scope | Field | Default |
|---|---|---:|
| Installation | `daily_tokens` | 10,000,000 |
| Installation | `daily_calls` | 2,000 |
| Installation | `monthly_tokens` | 100,000,000 |
| Account, across every project | `account_daily_tokens` | 1,000,000 |
| Account, across every project | `account_daily_calls` | 200 |
| Account, across every project | `account_monthly_tokens` | 10,000,000 |
| Per provider call | `max_output_tokens` | 2,048 |

These are defaults for absent global settings. Explicit saved limits and usage
ledgers are retained. New member grants start at 1,000,000 daily tokens, 200
daily calls and 10,000,000 monthly tokens; existing grants are unchanged. The
smaller command example above illustrates an explicit custom member limit.

Every account, including administrators, obeys the account and installation limits. A project member can have an additional lower per-project limit. No limit can be disabled with zero, `null` or a negative value. Account limits cannot exceed corresponding installation limits. `max_output_tokens` is between 256 and 8,192. Calendar periods are UTC. One active turn per account and at most two model calls per turn remain independent concurrency limits.

Each call writes its reservation in the same SQLite writer transaction as the request journal, before sending to the plugin. Input reservation counts the actual system and user prompt's UTF-8 bytes, rather than estimating one token per four characters, and adds 4,096 for provider framing plus the enforced output token limit. This is intentionally conservative for the built-in byte-backed tokenizers. A long project context may therefore be rejected even when an approximate tokenizer would predict less usage. The UI can show consumed and retained budget separately through the `config.budget` response.

Known positive provider token usage settles the reservation to the reported count. Zero/missing usage, timeout, network failure, cancelled paid work or a result that cannot be published retains the reservation. Clearing private history deletes chat rows but preserves the ledger. Concurrent requests are checked atomically against all three scopes; spreading requests across projects does not reset account usage. Budgets cover this chat module; the existing translation queue and AI team have their own controls.

V54 upgrade carries over known positive usage from older retained chat exchanges into the correct UTC periods. An older dispatched call with unknown usage had no enforced output bound, so its cost cannot be guessed safely: a separate `unreconciled_calls` barrier blocks all new paid chat calls until the installation operator reconciles its actual outcome. Older admission tombstones whose private turn was already erased also create this barrier; their project and date remain unknown rather than being guessed. Raising limits, deleting chat history and calendar rollover do not bypass that barrier. This release does not expose a reconciliation mutation to ordinary users. Retained journals provide evidence for operator investigation; deleted historical journals cannot be reconstructed. Older queued turns are failed before dispatch and older running turns become uncertain; neither is automatically sent again.

Only translation providers registered with `output_token_limit=True` are offered to chat. `TranslationRequest.max_output_tokens` is positive or `None`; bounded requests to an undeclared provider are rejected before dispatch. The built-in providers send the bound using the provider's actual output-limit API field. Plugins are trusted executable code; declaration is a contract, not a sandbox against a malicious plugin.

## Human-confirmed edits

`POST /api/v1/projects/{project_id}/ai-assistant/turns/{turn_id}/apply` takes `{operation_id, proposal_indexes, confirm:true}`. It applies only suggestions already shown to their owner, never arbitrary model commands. Current canonical translation roles, source/target evidence, revision, locks and plugin validators are checked. Selected edits, history, delivery outbox and private receipt commit together. A stale dialogue rejects the operation. No automatic edit happens when a model responds, and an AI chat grant alone does not permit editing.

Private chat, budget reservations and permission receipts are excluded from project ZIP and default support reports. Exported human-published AI-team proposals retain their provenance.

Graphics image input additionally reserves the verified model's declared
`ImageInputCapability.input_token_bound` on every dispatch. Private selected
image/version journals survive recovery but are excluded from exports and support
reports. Confirmed graphic text edits require `graphics_editor`, exact source and
localization revisions and a separate `apply-graphics` command. An AI-chat member
grant does not imply this role. See [Graphics AI](GRAPHICS_AI.md).
