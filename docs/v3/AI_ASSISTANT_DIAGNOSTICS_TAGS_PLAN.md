# AI assistant, diagnostics and dialogue tags: 12 October plan

Historical English summary prepared on 26 October 2026. Original `docs/v3/AI_ASSISTANT_DIAGNOSTICS_TAGS_PLAN.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `d871a00d437f65f440033e413478e048bc766a69a2322ad1ff86674459055fc9`. This records the dated implementation, not new release acceptance.

The accepted design used an in-app plugin/API-key chat independently of MCP. Translation providers were discovered by capability/registered SDK, with shared provider snapshots rather than model-brand lists. Canonical SQLite services, current ACLs, CSRF, bounded input and actor-scoped commands remained authoritative; no paid automatic retry or parallel translator/human-chat writer was introduced.

Scope: project tag catalog/assignments/history/search/ZIP remapping; private per-account project assistant with bounded reads/proposals; explicit write approval through existing services; administrator diagnostics with private redacted ZIP preview/download. Optional localhost checks did not prove internet reachability. Optional synthetic translation required cost consent and one no-retry call with durable receipt. Reports excluded keys/tokens/cookies/passwords/paths/IPs/prompts/dialogues/chats/database/raw logs and were never automatically sent to support.

The plan was recorded complete on 12 October. Tests used fake providers/temp projects; live migration required backup/health/data comparison. Current guides: [Assistant](../development/AI_ASSISTANT.md), [Tags](../development/DIALOGUE_TAGS.md), [Diagnostics](../development/SUPPORT_DIAGNOSTICS.md).
